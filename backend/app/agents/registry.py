from sqlalchemy import select
from sqlalchemy.orm import Session
from app.agents.base import AgentConfig, BaseAgent, config_from_spec
from app.agents.specs import AGENT_SPECS, AgentSpec
from app.core.errors import NotFound
from app.llm.gateway import LLMGateway


class AgentRegistry:
    def __init__(self):
        self.specs: dict[str, AgentSpec] = {s.id: s for s in AGENT_SPECS}
        self.configs: dict[str, AgentConfig] = {s.id: config_from_spec(s) for s in AGENT_SPECS}

    def get_spec(self, agent_id: str) -> AgentSpec:
        if agent_id not in self.specs:
            raise NotFound(f"Unknown agent '{agent_id}'")
        return self.specs[agent_id]

    def ids(self) -> list[str]:
        return list(self.specs)

    def sync_to_db(self, db: Session) -> None:
        """Persist configs + versioned prompts in PostgreSQL; DB overrides (provider/model/prompt) are loaded back."""
        from app.database.models import Agent
        for spec in AGENT_SPECS:
            cfg = self.configs[spec.id]
            row = db.get(Agent, spec.id)
            if row is None:
                db.add(Agent(id=spec.id, name=spec.name, description=spec.description, system_prompt=cfg.system_prompt,
                             prompt_version=cfg.prompt_version, config={"provider": None, "model": None,
                             "namespace": cfg.namespace, "tools": cfg.allowed_tools}))
            else:
                if row.system_prompt != cfg.system_prompt and row.prompt_version <= cfg.prompt_version:
                    pass  # operator edits in DB win; bump PROMPT_VERSION in code to force a refresh
                cfg.system_prompt, cfg.prompt_version = row.system_prompt, row.prompt_version
                cfg.provider = (row.config or {}).get("provider")
                cfg.model = (row.config or {}).get("model")


class AgentFactory:
    def __init__(self, registry: AgentRegistry, gateway: LLMGateway | None = None):
        self.registry, self.gateway = registry, gateway

    def create(self, agent_id: str) -> BaseAgent:
        self.registry.get_spec(agent_id)
        return BaseAgent(self.registry.configs[agent_id], self.gateway)


_registry: AgentRegistry | None = None


def get_agent_registry() -> AgentRegistry:
    global _registry
    if _registry is None:
        _registry = AgentRegistry()
    return _registry
