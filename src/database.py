# src/database.py
import os
import sys
import logging
import warnings
import ssl

from sqlalchemy import create_engine
import prestodb
from prestodb.auth import BasicAuthentication
from urllib3.exceptions import InsecureRequestWarning

import requests
from requests.adapters import HTTPAdapter
from urllib3.poolmanager import PoolManager

# Configure logger for database module
logger = logging.getLogger("database")


class TLSAdapter(HTTPAdapter):
    """
    Requests adapter that lets us provide a custom SSLContext.
    """
    def __init__(self, ssl_context: ssl.SSLContext | None = None, **kwargs):
        self.ssl_context = ssl_context
        super().__init__(**kwargs)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        pool_kwargs["ssl_context"] = self.ssl_context
        self.poolmanager = PoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            **pool_kwargs,
        )


def get_pg_engine():
    """
    Constructs the PostgreSQL connection engine using environment variables.
    """
    user = os.getenv("PG_USERNAME")
    password = os.getenv("PG_PASSWORD")
    host = os.getenv("PG_HOST")
    port = os.getenv("PG_PORT", "5432")
    db = os.getenv("PG_DATABASE")

    if not all([user, host, db]):
        logger.error("Missing Postgres environment variables")
        sys.exit(1)

    url = f"postgresql://{user}:{password}@{host}:{port}/{db}"
    return create_engine(url)


def _parse_presto_host_port(jdbc_url: str) -> tuple[str, int]:
    clean_url = jdbc_url.replace("jdbc:presto://", "").replace("jdbc:trino://", "")
    host_port = clean_url.split("/")[0]

    if ":" in host_port:
        host, port_str = host_port.split(":", 1)
        return host, int(port_str)

    return host_port, 443


def _build_presto_http_session(use_ssl: bool) -> requests.Session:
    """
    Build a requests.Session with specific TLS configurations.
    """
    verification_mode = os.getenv("IDM_PROP_SSL_VERIFICATION", "FULL").strip().upper()

    # Determine verify value
    if verification_mode in {"NONE", "FALSE", "0"}:
        verify_value: bool | str = False
    elif verification_mode in {"CA_BUNDLE", "CABUNDLE", "CA"}:
        ca_path = os.getenv("IDM_CA_BUNDLE")
        if not ca_path:
            # Fallback to current directory pem if not set but CA_BUNDLE requested
            ca_path = os.path.join(os.getcwd(), "presto-ca-bundle.pem")
        
        if not os.path.exists(ca_path):
            logger.error(f"CA Bundle not found at: {ca_path}")
            sys.exit(1)
        verify_value = ca_path
    else:
        # Check if environment variable REQUESTS_CA_BUNDLE is set by Makefile/shell
        verify_value = os.getenv("REQUESTS_CA_BUNDLE", True)

    session = requests.Session()
    session.verify = verify_value

    if use_ssl:
        ssl_context = ssl.create_default_context()
        if verify_value is False:
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
        
        # Apply CA bundle to context if it's a path
        if isinstance(verify_value, str) and os.path.exists(verify_value):
            ssl_context.load_verify_locations(cafile=verify_value)

        legacy = os.getenv("IDM_SSL_LEGACY", "false").lower() == "true"
        if legacy:
            ssl_context.set_ciphers("DEFAULT@SECLEVEL=1")

        session.mount("https://", TLSAdapter(ssl_context=ssl_context))

    if verify_value is False:
        warnings.filterwarnings("ignore", category=InsecureRequestWarning)

    return session


def get_presto_conn():
    """
    Constructs the Presto connection using the presto-python-client.
    """
    jdbc_url = os.getenv("IDM_JDBC_URL", "")
    username = os.getenv("IDM_USERNAME")
    password = os.getenv("IDM_PASSWORD")

    if not jdbc_url or not username:
        raise ValueError("Missing IDM_JDBC_URL or IDM_USERNAME")

    host, port = _parse_presto_host_port(jdbc_url)
    use_ssl = os.getenv("IDM_PROP_SSL", "false").lower() == "true"
    http_session = _build_presto_http_session(use_ssl=use_ssl)

    logger.info(
        "Presto Connection | %s:%s | User: %s | SSL: %s | Verify: %s",
        host, port, username, use_ssl, http_session.verify
    )

    return prestodb.dbapi.connect(
        host=host,
        port=port,
        user=username,
        catalog="epm_enterprise_sensitive_dimensions_black_2",
        schema="epm_enterprise_sensitive_dimensions_black_2_v",
        http_scheme="https" if use_ssl else "http",
        auth=BasicAuthentication(username, password) if password else None,
        http_session=http_session,
    )