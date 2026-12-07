import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-test-secret-key-0123456789")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://omnimind:omnimind@localhost:5432/omnimind_test")
os.environ.setdefault("OTEL_ENABLED", "false")
