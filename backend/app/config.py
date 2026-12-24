import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import URL


@dataclass(frozen=True)
class Settings:
    database: URL
    origin: str
    production: bool
    lifetime_seconds: int = 86400

    @property
    def cookie(self):
        return "__Host-dqp" if self.production else "dqp_local"

    @classmethod
    def load(cls):
        mode = os.environ.get("DQP_MODE", "production")
        origin = os.environ["DQP_ORIGIN"]
        url = urlsplit(origin)
        if (mode not in {"local", "production"} or not url.hostname or "@" in url.netloc
                or any(c.isspace() or c in ",\\*" for c in origin)
                or url.port == 0 or url.netloc.endswith(":")):
            raise ValueError("Invalid mode or browser origin")
        if origin != f"{url.scheme}://{url.netloc}" or url.scheme not in {"https", "http"}:
            raise ValueError("Provide a single origin without a path")
        if mode == "production" and url.scheme != "https":
            raise ValueError("HTTPS is required in production")
        if mode == "local" and url.hostname not in {"localhost", "127.0.0.1"}:
            raise ValueError("Local mode requires a loopback origin")
        host = os.environ["DQP_DB_HOST"]
        if mode == "production":
            if (not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", host)
                    or "-pooler." in host or not os.environ["POSTGRES_PASSWORD"]
                    or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*(?::[0-9]+)?", url.netloc)):
                raise ValueError("Use a canonical HTTPS origin and a direct database hostname")
        database = URL.create(
            "postgresql+psycopg", username=os.getenv("DQP_DB_USER", "dataquality"),
            password=os.environ["POSTGRES_PASSWORD"], host=host,
            port=int(os.environ["DQP_DB_PORT"]), database=os.getenv("DQP_DB_NAME", "dataquality"),
            query={"sslmode": "verify-full", "sslrootcert": os.getenv("PGSSLROOTCERT", "system")}
            if mode == "production" else {},
        )
        return cls(database, origin, mode == "production")
