"""
The settings of ``kartograf server`` (ADR-063 decision 8, DEV-18.1).

The limits, the hosts and the trusted proxies are keys of ``[kartograf]`` of
``nogat.toml`` and variables ``KARTOGRAF_<KEY>`` (``kartograf.config``); the keys of
its clients come from their key file (AGI-6.13); the files of the server are
under the shared directories: the metadata cache ``<cache_dir>/kartograf/metadata.db``
(its index cache), the logs ``<state_dir>/kartograf/logs`` (DEV-12.6) and the daily
totals ``<data_dir>/kartograf/stats.jsonl`` (DEV-15.11). No key of any source is read.
"""

from dataclasses import dataclass
from pathlib import Path

from tuga import ClientKeys

from kartograf import config
from kartograf.cache.defaults import default_cache_path
from kartograf.server.stats import STATS_FILE

__all__ = ["ServerSettings"]


@dataclass(frozen=True)
class ServerSettings:
    """What ``kartograf server`` limits and where it keeps its files.

    Attributes
    ----------
    index_max_age : int
        Seconds an index answer of the metadata cache is reused by a plan (the
        ``refresh_ttl_seconds`` of the server's cache, ADR-056).
    plan_limit, plan_window : int
        Plans (and scripts that plan) of one client per that many seconds.
    plan_max_units : int
        Units of one plan.
    plan_max_requests : int
        Requests to the sources of one plan or availability report.
    search_max_sheets : int
        Sheets of one search (``sheet find``, the descendants of ``sheet parse``).
    request_limit, request_window : int
        Requests of one client per that many seconds (DEV-15.9).
    client_calls : int
        Calls of one client that use the network or search sheets at a time.
    trusted_proxies : tuple of str
        The addresses and networks whose ``X-Forwarded-For`` counts (AGI-6.9).
    hosts : tuple of str
        The names and addresses the server answers to beside ``localhost`` and the
        loopback addresses (``config.served_hosts``).
    cache_path : Path
        The metadata cache, the server's index cache.
    log_dir : Path
        The directory of the logs ``nogat-log/1``.
    stats_path : Path
        The file of the daily totals.
    clients : ClientKeys, optional
        The keys of its clients, such as a front; with them every request but
        ``/health`` needs one and each key is one client of the limits (AGI-6.13).
    """

    index_max_age: int
    plan_limit: int
    plan_window: int
    plan_max_units: int
    plan_max_requests: int
    search_max_sheets: int
    request_limit: int
    request_window: int
    client_calls: int
    trusted_proxies: tuple[str, ...]
    hosts: tuple[str, ...]
    cache_path: Path
    log_dir: Path
    stats_path: Path
    clients: ClientKeys | None = None

    @classmethod
    def from_config(cls) -> "ServerSettings":
        """Return the settings in force (``kartograf.config``).

        An invalid value is the default, as everywhere (``check_config`` raises it).

        Raises
        ------
        ConfigError
            The key file of the clients cannot be used (``config.client_keys``).
        """
        return cls(
            index_max_age=config.limit("index_max_age"),
            plan_limit=config.limit("plan_limit"),
            plan_window=config.limit("plan_window"),
            plan_max_units=config.limit("plan_max_units"),
            plan_max_requests=config.limit("plan_max_requests"),
            search_max_sheets=config.limit("search_max_sheets"),
            request_limit=config.limit("request_limit"),
            request_window=config.limit("request_window"),
            client_calls=config.limit("client_calls"),
            trusted_proxies=config.trusted_proxies(),
            hosts=config.served_hosts(),
            cache_path=default_cache_path(),
            log_dir=config.state_dir() / config.TOOL / "logs",
            stats_path=config.data_dir() / config.TOOL / STATS_FILE,
            clients=config.client_keys(),
        )

    def summary(self) -> dict[str, object]:
        """Return the limits for the lifecycle record ``start``.

        No path, no key and no address (DEV-12.5): the trusted proxies stay out.
        """
        return {
            "index_max_age": self.index_max_age,
            "plan_limit": self.plan_limit,
            "plan_window": self.plan_window,
            "plan_max_units": self.plan_max_units,
            "plan_max_requests": self.plan_max_requests,
            "search_max_sheets": self.search_max_sheets,
            "request_limit": self.request_limit,
            "request_window": self.request_window,
            "client_calls": self.client_calls,
        }
