"""Central Tool Registry. Only the calculator is implemented; every other tool is registered
as NOT configured until you choose a provider (no fake results are returned)."""
import ast
import operator
from typing import Any, Callable, Optional
from pydantic import BaseModel
from app.core.errors import ConfirmationRequired, Forbidden, NotConfiguredError, NotFound


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict
    output_schema: dict
    allowed_agents: list[str]  # ["*"] = all
    risk: str  # low | medium | high
    requires_confirmation: bool = False
    timeout_s: float = 10
    retries: int = 0
    audit: bool = True
    implemented: bool = False
    needs: Optional[str] = None  # missing dependency, shown to the admin


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.Mod: operator.mod}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        l, r = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(r) > 100:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](l, r)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported expression")


def calculator(expression: str) -> dict:
    if len(expression) > 200:
        raise ValueError("expression too long")
    return {"result": _eval(ast.parse(expression, mode="eval").body)}


class ToolRegistry:
    def __init__(self):
        self._specs: dict[str, ToolSpec] = {}
        self._impl: dict[str, Callable[..., Any]] = {}

    def register(self, spec: ToolSpec, impl: Callable[..., Any] | None = None):
        spec.implemented = impl is not None
        self._specs[spec.name] = spec
        if impl:
            self._impl[spec.name] = impl

    def list(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def execute(self, name: str, agent_id: str, args: dict, *, confirmed: bool = False, user_id: str | None = None):
        spec = self._specs.get(name)
        if not spec:
            raise NotFound(f"Unknown tool '{name}'")
        if "*" not in spec.allowed_agents and agent_id not in spec.allowed_agents:
            raise Forbidden(f"Agent '{agent_id}' may not use tool '{name}'")
        if spec.requires_confirmation and not confirmed:
            raise ConfirmationRequired(f"Tool '{name}' needs explicit user confirmation before it runs")
        if name not in self._impl:
            raise NotConfiguredError(f"Tool '{name}' is not configured. Needs: {spec.needs or 'a provider decision'}")
        result = self._impl[name](**args)
        if spec.audit:
            try:
                from app.database.session import session_scope
                from app.database.models import AuditLog
                with session_scope() as db:
                    db.add(AuditLog(user_id=user_id, action=f"tool:{name}", resource=agent_id,
                                    detail={"args_keys": list(args.keys())}))
            except Exception:
                pass
        return result


def _stub(name, desc, agents, risk, needs, confirm=False):
    return ToolSpec(name=name, description=desc, input_schema={"type": "object"}, output_schema={"type": "object"},
                    allowed_agents=agents, risk=risk, requires_confirmation=confirm, needs=needs)


def build_registry() -> ToolRegistry:
    r = ToolRegistry()
    r.register(ToolSpec(
        name="calculator", description="Evaluate an arithmetic expression safely.",
        input_schema={"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        output_schema={"type": "object", "properties": {"result": {"type": "number"}}},
        allowed_agents=["*"], risk="low"), calculator)
    r.register(_stub("web_search", "Search the web", ["*"], "low", "a search provider (e.g. Tavily/Brave/SerpAPI) + API key"))
    r.register(_stub("weather", "Weather lookup", ["travel", "agriculture", "local_discovery", "fitness"], "low", "a weather API provider"))
    r.register(_stub("maps", "Maps/places lookup", ["travel", "local_discovery", "real_estate"], "low", "a maps API provider"))
    r.register(_stub("product_search", "Product search", ["shopping"], "low", "a product search API"))
    r.register(_stub("news", "News headlines", ["news"], "low", "a news API provider"))
    r.register(_stub("medical_reference", "Medical reference lookup", ["healthcare"], "medium", "a medical reference source"))
    r.register(_stub("code_sandbox", "Sandboxed code execution", ["coding"], "high", "a sandbox runtime decision (Docker?)", True))
    r.register(_stub("purchase", "Make a purchase", ["shopping"], "high", "a commerce integration", True))
    r.register(_stub("booking", "Make a booking", ["travel", "local_discovery"], "high", "a booking integration", True))
    r.register(_stub("send_message", "Send a message on the user's behalf", ["relationships", "career"], "high", "a messaging integration", True))
    r.register(_stub("financial_transaction", "Execute a financial transaction", ["personal_finance", "investment"], "high", "a banking integration", True))
    return r


_registry: ToolRegistry | None = None


def get_tool_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = build_registry()
    return _registry
