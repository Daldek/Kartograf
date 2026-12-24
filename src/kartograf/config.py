"""
The user environment of Kartograf: ``nogat.toml``, variables and user directories.

A setting comes from the first of: the command-line option, the environment
variable ``KARTOGRAF_<KEY>``, the shared variable ``NOGAT_<KEY>`` (only the
shared keys ``data_dir``, ``cache_dir``, ``state_dir``, ``lang`` and ``log_level``), the
section ``[kartograf]`` of ``nogat.toml``, the section ``[nogat]`` of it (shared keys
only) and the built-in default (DEV-18.1, ECO-028). An empty variable counts as
unset. The file is ``nogat.toml`` in ``platformdirs.user_config_path("nogat")``
or the path in ``NOGAT_CONFIG``; it is read with ``tomllib`` and its absence is
no error. No credential stands in it (DEV-18.4). The keys of the clients of
``kartograf server`` (``KARTOGRAF_FRONT_KEY``, AGI-6.13) come from the key file
``<config>/nogat/keys/kartograf-front.key``, else from the file that
``KARTOGRAF_FRONT_KEY_FILE`` names; ``CLMS_CREDENTIALS``, the account of CORINE's
GeoTIFF, from ``kartograf-clms-credentials.key`` there, else from the file of
``CLMS_CREDENTIALS_FILE``. A variable that holds one is an error (DEV-13.1).

The settings are:

- ``root`` (``KARTOGRAF_ROOT``): the store, default ``<data_dir>/kartograf`` (DEV-19.2);
- ``data_dir`` (``KARTOGRAF_DATA_DIR``, ``NOGAT_DATA_DIR``): the parent of the
  stores, default the user data directory of ``nogat``;
- ``cache_dir`` (``KARTOGRAF_CACHE_DIR``, ``NOGAT_CACHE_DIR``): the parent of
  the caches, default the user cache directory of ``nogat``;
- ``state_dir`` (``KARTOGRAF_STATE_DIR``, ``NOGAT_STATE_DIR``): the parent of the
  state kept between runs, the logs of ``kartograf server`` among it
  (``<state_dir>/kartograf/logs``, DEV-12.6), default the user state directory of
  ``nogat`` (DEV-18.2);
- ``lang`` (``KARTOGRAF_LANG``, ``NOGAT_LANG``): ``pl`` or ``en``, default ``pl``;
- ``log_level`` (``KARTOGRAF_LOG_LEVEL``, ``NOGAT_LOG_LEVEL``): the lowest level of the
  log records on stderr (``debug``, ``info``, ``warning``, ``error``, ``critical``),
  default ``warning``; ``--verbose`` and ``--quiet`` of a call win (DEV-12.2);
- ``debug`` (``KARTOGRAF_DEBUG``): print tracebacks and every library log record;
- ``port`` (``KARTOGRAF_PORT``): the TCP port of ``kartograf server``, default 8065;
- the limits of ``kartograf server`` (ADR-063), each a whole number of at least 1:
  ``index_max_age`` (seconds an index answer of the metadata cache is reused by a
  plan, default 86400), ``plan_limit`` per ``plan_window`` (plans of one client per
  that many seconds, default 20 per 600), ``plan_max_units`` (units of one plan,
  default 500), ``plan_max_requests`` (requests to the sources of one plan or
  availability report, default 2500), ``search_max_sheets`` (sheets of one search,
  default 25000), ``request_limit`` per ``request_window`` (requests of one client,
  default 300 per 60, DEV-15.9) and ``client_calls`` (calls of one client that use the
  network or search sheets at a time, default 2);
- ``trusted_proxies``, the addresses or networks whose ``X-Forwarded-For`` the server
  believes (AGI-6.9; ``unix``: every peer of a Unix socket), a TOML list or the
  addresses joined by ``,`` in the variable, default ``127.0.0.1``;
- ``allowed_hosts``, the names and addresses the server answers to beside
  ``localhost``, the loopback addresses, the address of ``--host`` and the hosts of
  ``[nogat] gui``, a list written the same way, default none.

The command-line options of a call (there are none for these keys yet) go
before every layer here; ``get_config`` reports what the environment and the
file give. The library never writes into the current directory: the metadata
cache is ``<cache_dir>/kartograf/metadata.db`` (DEV-18.2).

Examples
--------
>>> from kartograf.config import get_config
>>> get_config().keys["lang"].value
'pl'
"""

import contextlib
import ipaddress
import logging
import os
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Final, Literal
from urllib.parse import urlsplit

import platformdirs

from kartograf.exceptions import ConfigError, ValidationError
from kartograf.marker import MARKER
from kartograf.messages import Lang, Message, message
from kartograf.serialization import Document

if TYPE_CHECKING:
    from tuga import ClientKeys, CredentialSource

__all__ = [
    "Config",
    "ConfigFile",
    "Credential",
    "Setting",
    "StoreInfo",
    "StoreRoot",
    "cache_dir",
    "check_config",
    "client_keys",
    "config_file",
    "credential_source",
    "data_dir",
    "debug",
    "get_config",
    "human_language",
    "limit",
    "log_level",
    "resolve",
    "resolve_root",
    "served_hosts",
    "state_dir",
    "store_root",
    "trusted_proxies",
    "tuga_errors",
]

APP: Final = "nogat"
TOOL: Final = "kartograf"
PREFIX: Final = "KARTOGRAF_"
SHARED_PREFIX: Final = "NOGAT_"
CONFIG_ENV: Final = "NOGAT_CONFIG"
CONFIG_FILENAME: Final = "nogat.toml"
SHARED_KEYS: Final[tuple[str, ...]] = (
    "data_dir",
    "cache_dir",
    "state_dir",
    "lang",
    "log_level",
)
"""Keys of ``[nogat]`` and ``NOGAT_<KEY>``: the same for every tool of the ecosystem."""
INT_KEYS: Final[Mapping[str, int]] = {
    "port": 8065,
    "index_max_age": 86400,
    "plan_limit": 20,
    "plan_window": 600,
    "plan_max_units": 500,
    "plan_max_requests": 2500,
    "search_max_sheets": 25000,
    "request_limit": 300,
    "request_window": 60,
    "client_calls": 2,
}
"""The port and the limits of ``kartograf server``, their defaults (ADR-063)."""
PORT_MAX: Final = 65535
"""The largest TCP port."""
LIST_KEYS: Final[Mapping[str, tuple[str, ...]]] = {
    "trusted_proxies": ("127.0.0.1",),
    "allowed_hosts": (),
}
"""Settings that are lists of texts, with their defaults (AGI-6.9)."""
KEYS: Final[tuple[str, ...]] = (
    "root",
    "data_dir",
    "cache_dir",
    "state_dir",
    "lang",
    "log_level",
    "debug",
    *INT_KEYS,
    *LIST_KEYS,
)
"""Every setting of Kartograf, in the order of ``config show``."""
PATH_KEYS: Final[tuple[str, ...]] = ("root", "data_dir", "cache_dir", "state_dir")
FRONT_KEY: Final = "KARTOGRAF_FRONT_KEY"
"""The keys of the clients of ``kartograf server`` (AGI-6.13), as ``config show``
names them."""
CLMS_CREDENTIALS: Final = "CLMS_CREDENTIALS"
"""The account of the CLMS API, which the Auth Proxy reads (``kartograf.auth``)."""
CREDENTIALS: Final[Mapping[str, str]] = {
    FRONT_KEY: "front",
    CLMS_CREDENTIALS: "clms-credentials",
}
"""The credentials and ``<name>`` of their fixed files ``keys/kartograf-<name>.key``;
``<CREDENTIAL>_FILE`` names another file (DEV-18.4). A variable of the credential's
own name is never read and stops what needs it. None stands in ``nogat.toml``."""
LANGUAGES: Final[tuple[str, ...]] = ("pl", "en")
DEFAULT_LANG: Final = "pl"
LOG_LEVELS: Final[tuple[str, ...]] = ("debug", "info", "warning", "error", "critical")
_WORDS: Final[Mapping[str, tuple[str, ...]]] = {
    "lang": LANGUAGES,
    "log_level": LOG_LEVELS,
}
"""The settings that are one of a few words, in any case."""
_NOT_A_WORD: Final[Mapping[str, str]] = {
    "lang": "config.lang_not_allowed",
    "log_level": "config.log_level_not_allowed",
}
_FALSE_WORDS: Final = frozenset({"", "0", "false", "no", "off"})

SettingSource = Literal["default", "env", "file"]


@dataclass(frozen=True)
class ConfigFile:
    """
    The user's ``nogat.toml``, read once.

    Attributes
    ----------
    path : pathlib.Path
        Location of the file.
    source : {"default", "NOGAT_CONFIG"}
        Whether ``path`` is the platform default or comes from ``NOGAT_CONFIG``.
    exists : bool
        Whether the file exists.
    sections : Mapping of str to Mapping of str to object
        The tables ``nogat`` and ``kartograf`` (empty when the file is missing
        or unusable); the tables of other tools are not read.
    error : str or None
        Why the file cannot be used (unreadable, not UTF-8 text, invalid TOML,
        a section that is not a table, or a missing file named by
        ``NOGAT_CONFIG``); ``None`` when it is usable or simply absent.
    """

    path: Path
    source: Literal["default", "NOGAT_CONFIG"]
    exists: bool
    sections: Mapping[str, Mapping[str, Any]]
    error: str | None


@dataclass(frozen=True)
class Found:
    """
    A setting found outside the built-in default.

    Attributes
    ----------
    value : object
        The raw value (the text of a variable, the TOML value of a file).
    source : {"env", "file"}
        Where it was found.
    name : str
        The variable (``KARTOGRAF_ROOT``) or the table (``[kartograf]``).
    """

    value: Any
    source: Literal["env", "file"]
    name: str


@dataclass(frozen=True)
class Setting:
    """
    One setting with the layer that gave its value.

    Attributes
    ----------
    value : pathlib.Path, str, bool, int or tuple of str
        The value in force: a directory (``root``, ``data_dir``, ``cache_dir``,
        ``state_dir``; ``~`` expanded), a word (``lang``, ``log_level``), a flag
        (``debug``), a whole number (the port and the limits of the server) or a list
        (``trusted_proxies``, ``allowed_hosts``).
    source : {"default", "env", "file"}
        The layer: the built-in default, a variable or ``nogat.toml``.
    name : str or None
        The variable or the table that gave the value; ``None`` for the default.
    error : str or None
        Why the value cannot be used (``check_config`` raises it); ``None``
        when it is valid.
    """

    value: Path | str | bool | int | tuple[str, ...]
    source: SettingSource
    name: str | None
    error: str | None = None


@dataclass(frozen=True)
class NamedSetting:
    """A ``Setting`` with its key: a row of ``config show`` (DEV-18.6)."""

    key: str
    value: Path | str | bool | int | tuple[str, ...]
    source: SettingSource
    name: str | None
    error: str | None


@dataclass(frozen=True)
class IgnoredKey:
    """A key of ``[kartograf]`` that no setting uses (``config_file.ignored``)."""

    key: str
    reason: Literal["credential", "unknown"]


@dataclass(frozen=True)
class ConfigFileInfo:
    """
    The settings file as ``config show`` reports it.

    ``ignored`` lists the keys of ``[kartograf]`` that no setting uses: a
    credential (none stands in this file) or an unknown key.
    """

    path: Path
    source: Literal["default", "NOGAT_CONFIG"]
    exists: bool
    error: str | None
    ignored: tuple[IgnoredKey, ...]


@dataclass(frozen=True)
class Credential:
    """
    Where a credential comes from, never its value (DEV-18.6).

    Attributes
    ----------
    name : str
        The variable the credential is known by (``CLMS_CREDENTIALS``).
    state : {"present", "missing"}
        Whether one of its places has it.
    files : tuple of str
        Its two places in their order: the key file of the configuration directory
        and the variable that names another file.
    source : str or None
        The place it comes from; ``None`` when missing.
    hidden : bool
        Whether the key file takes the place of the one the variable names.
    """

    name: str
    state: Literal["present", "missing"]
    files: tuple[str, ...]
    source: str | None
    hidden: bool


@dataclass(frozen=True)
class StoreInfo:
    """
    The store root with its source and size (DEV-18.6).

    Attributes
    ----------
    root : pathlib.Path
        The store root of DEV-19.2: ``root`` of the settings, else
        ``<data_dir>/kartograf``.
    source, name : str
        The layer of ``root`` and its variable or table (``None`` for the default).
    exists : bool
        Whether the root is a directory.
    size_bytes : int or None
        Bytes of the files below the root, a hard-linked file counted once;
        ``None`` while the directory does not exist.
    """

    root: Path
    source: SettingSource
    name: str | None
    exists: bool
    size_bytes: int | None


@dataclass(frozen=True)
class StoreRoot:
    """
    The default store root, resolved without reading the store (DEV-19.2).

    Attributes
    ----------
    root : pathlib.Path
        The store root: ``--root`` aside, ``KARTOGRAF_ROOT``, ``[kartograf] root``
        of ``nogat.toml``, else ``<data_dir>/kartograf``; ``~`` expanded.
    source : {"default", "env", "file"}
        The layer that gave the root.
    name : str or None
        The variable or the table that gave it; ``None`` for the default.
    marker_exists : bool
        Whether ``kartograf-store.json`` is a file in the root. The directory may
        be missing; then the marker does not exist either.
    """

    root: Path
    source: SettingSource
    name: str | None
    marker_exists: bool


@dataclass(frozen=True)
class Config(Document):
    """
    The settings in force and where each comes from (``kartograf-config/1``, DEV-18.6).

    Attributes
    ----------
    version : str
        The version of Kartograf.
    config_file : ConfigFileInfo
        The path of ``nogat.toml``, whether it exists, why it cannot be used
        and the keys of ``[kartograf]`` that nothing reads.
    keys : Mapping of str to Setting
        Every setting (``root``, ``data_dir``, ``cache_dir``, ``lang``,
        ``debug``, ...) with its value, ``source`` and ``name``.
        The JSON has them twice: ``settings``, a list whose rows have their
        ``key``, and ``keys``, this mapping, until 0.18.0.
    credentials : tuple of Credential
        Each credential with where it comes from; the value is never given.
    store : StoreInfo
        The store root with its source and size.
    """

    SCHEMA = "kartograf-config/1"
    JSON_KEYS = (
        "tool",
        "version",
        "config_file",
        "settings",
        "keys",
        "credentials",
        "store",
    )
    JSON_FILL: ClassVar[Mapping[str, object]] = {"tool": TOOL}

    version: str
    config_file: ConfigFileInfo
    keys: Mapping[str, Setting]
    credentials: tuple[Credential, ...]
    store: StoreInfo

    @property
    def settings(self) -> tuple[NamedSetting, ...]:
        """The settings as rows, in the order of ``keys``."""
        return tuple(
            NamedSetting(key, found.value, found.source, found.name, found.error)
            for key, found in self.keys.items()
        )


def default_data_dir() -> Path:
    """Return the default ``data_dir``: the user data directory of ``nogat``."""
    return Path(platformdirs.user_data_path(APP))


def default_cache_dir() -> Path:
    """Return the default ``cache_dir``: the user cache directory of ``nogat``."""
    return Path(platformdirs.user_cache_path(APP))


def config_file() -> ConfigFile:
    """
    Read ``nogat.toml`` (the file named by ``NOGAT_CONFIG`` or the default).

    Returns
    -------
    ConfigFile
        The file and its tables; ``error`` says why a file cannot be used (the
        tables are then empty), a missing default file is no error.
    """
    explicit = os.environ.get(CONFIG_ENV)
    source: Literal["default", "NOGAT_CONFIG"] = (
        "NOGAT_CONFIG" if explicit else "default"
    )
    path = (
        Path(explicit).expanduser()
        if explicit
        else Path(platformdirs.user_config_path(APP)) / CONFIG_FILENAME
    )

    def unusable(error: str | None, *, exists: bool) -> ConfigFile:
        return ConfigFile(path, source, exists, {}, error)

    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        # A missing default file is the normal case; a named one is a mistake.
        missing = message("config.file_missing") if explicit else None
        return unusable(missing, exists=False)
    except UnicodeDecodeError:
        return unusable(message("config.file_not_utf8"), exists=True)
    except OSError as error:
        return unusable(
            message("config.file_unreadable", error=error.strerror or str(error)),
            exists=True,
        )
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return unusable(
            message("config.file_invalid_toml", error=str(error)), exists=True
        )
    sections: dict[str, Mapping[str, Any]] = {}
    for name in (APP, TOOL):
        table = document.get(name, {})
        if not isinstance(table, dict):
            return unusable(message("config.section_not_table", name=name), exists=True)
        sections[name] = table
    return ConfigFile(path, source, True, sections, None)


def lookup(key: str) -> Found | None:
    """
    Find ``key`` in the environment and in ``nogat.toml``, in the order of DEV-18.1.

    Command-line options are not consulted here; they belong to the layer above.

    Parameters
    ----------
    key : str
        A setting name (``cache_dir``); the variables are ``KARTOGRAF_<KEY>``
        and, for a shared key, ``NOGAT_<KEY>``.

    Returns
    -------
    Found or None
        The first layer that holds a non-empty value, or ``None`` for the
        built-in default.
    """
    variables = [f"{PREFIX}{key.upper()}"]
    if key in SHARED_KEYS:
        variables.append(f"{SHARED_PREFIX}{key.upper()}")
    for variable in variables:
        if value := os.environ.get(variable):
            return Found(value, "env", variable)
    sections = config_file().sections
    for section, allowed in ((TOOL, True), (APP, key in SHARED_KEYS)):
        table = sections.get(section, {})
        if allowed and key in table and table[key] not in ("", None):
            return Found(table[key], "file", f"[{section}]")
    return None


def _flag(raw: object) -> bool:
    """Return a ``debug`` value as a flag (``0``, ``false``, ``no``, ``off``: off)."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int | float):
        return raw != 0
    return str(raw).strip().lower() not in _FALSE_WORDS


def _number(key: str, raw: object) -> int | None:
    """Return a key of ``INT_KEYS`` as a whole number of at least 1, else ``None``."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, str) and raw.strip().isdigit():
        raw = int(raw.strip())
    if not isinstance(raw, int) or raw < 1 or (key == "port" and raw > PORT_MAX):
        return None
    return raw


def _addresses(raw: object) -> tuple[str, ...] | None:
    """Return ``trusted_proxies`` as addresses or networks, or ``None`` when invalid.

    A list of texts (``nogat.toml``) or the texts joined by ``,`` (a variable);
    each is an IPv4 or IPv6 address or network (``127.0.0.1``, ``192.0.2.0/24``) or
    ``unix``, every peer of a Unix socket.
    """
    found = _texts(raw)
    for item in found or ():
        try:
            if item != "unix":
                ipaddress.ip_network(item)
        except ValueError:
            return None
    return found


def _texts(raw: object) -> tuple[str, ...] | None:
    """Return a list of texts, or the texts a variable joins by ``,``, stripped."""
    if isinstance(raw, str):
        return tuple(part.strip() for part in raw.split(",") if part.strip())
    if isinstance(raw, list) and all(isinstance(item, str) for item in raw):
        return tuple(item.strip() for item in raw)
    return None


def _list(key: str, raw: object) -> tuple[str, ...] | None:
    """Return the value of a key of ``LIST_KEYS``, or ``None`` when it is invalid."""
    return _addresses(raw) if key == "trusted_proxies" else _texts(raw)


def _invalid(key: str, raw: object) -> Message | None:
    """Return why ``raw`` is not a valid value of ``key`` (``None``: it is valid)."""
    if key in PATH_KEYS:
        return None if isinstance(raw, str) else message("config.directory_not_text")
    if key in INT_KEYS:
        if _number(key, raw) is not None:
            return None
        return message("config.not_port" if key == "port" else "config.not_positive")
    if key in LIST_KEYS:
        if _list(key, raw) is not None:
            return None
        if key == "trusted_proxies":
            return message("config.not_addresses")
        return message("config.not_names")
    if key in _WORDS:
        value = raw.strip().lower() if isinstance(raw, str) else raw
        if value not in _WORDS[key]:
            return message(_NOT_A_WORD[key], allowed=", ".join(_WORDS[key]))
    elif key == "debug" and not isinstance(raw, str | bool | int):
        return message("config.debug_not_flag")
    return None


def default_state_dir() -> Path:
    """Return the default ``state_dir``: the user state directory of ``nogat``."""
    return Path(platformdirs.user_state_path(APP))


def _default(key: str) -> Path | str | bool | int | tuple[str, ...]:
    if key in INT_KEYS:
        return INT_KEYS[key]
    if key in LIST_KEYS:
        return LIST_KEYS[key]
    match key:
        case "data_dir":
            return default_data_dir()
        case "cache_dir":
            return default_cache_dir()
        case "state_dir":
            return default_state_dir()
        case "root":
            return data_dir() / TOOL
        case "lang":
            return DEFAULT_LANG
        case "log_level":
            return "warning"
        case _:
            return False


def resolve(key: str) -> Setting:
    """
    Resolve one setting by the order of DEV-18.1.

    Parameters
    ----------
    key : str
        One of ``KEYS``.

    Returns
    -------
    Setting
        The value in force and its source. A value that is not valid is not
        applied: the setting has the default and ``error`` says why the given
        value was dropped (``check_config`` raises it).

    Raises
    ------
    KeyError
        ``key`` is not a setting of Kartograf.
    """
    if key not in KEYS:
        raise KeyError(key)
    found = lookup(key)
    if found is None:
        return Setting(_default(key), "default", None)
    error = _invalid(key, found.value)
    if error is not None:
        error = message("config.setting_error", name=found.name, key=key, error=error)
        return Setting(_default(key), "default", None, error)
    value: Path | str | bool | int | tuple[str, ...] | None
    if key in PATH_KEYS:
        value = Path(found.value).expanduser()
    elif key in INT_KEYS:
        value = _number(key, found.value)
    elif key in LIST_KEYS:
        value = _list(key, found.value)
    elif key in _WORDS:
        value = found.value.strip().lower()
    else:
        value = _flag(found.value)
    assert value is not None  # _invalid
    return Setting(value, found.source, found.name)


def _path(key: str) -> Path:
    return Path(str(resolve(key).value))


def data_dir() -> Path:
    """Return ``data_dir``: the parent of the stores (``<data_dir>/kartograf``)."""
    return _path("data_dir")


def cache_dir() -> Path:
    """Return ``cache_dir``: the parent of the caches (``<cache_dir>/kartograf``)."""
    return _path("cache_dir")


def state_dir() -> Path:
    """Return ``state_dir``: the parent of the state (``<state_dir>/kartograf``)."""
    return _path("state_dir")


def limit(key: str) -> int:
    """Return a whole number of ``kartograf server`` (``port``, ``plan_limit``, ...).

    Raises
    ------
    KeyError
        ``key`` is not one of ``INT_KEYS``.
    """
    if key not in INT_KEYS:
        raise KeyError(key)
    value = resolve(key).value
    assert isinstance(value, int)  # INT_KEYS resolve to int
    return value


def trusted_proxies() -> tuple[str, ...]:
    """Return the addresses and networks whose ``X-Forwarded-For`` counts (AGI-6.9)."""
    value = resolve("trusted_proxies").value
    assert isinstance(value, tuple)  # LIST_KEYS resolve to tuples
    return value


def served_hosts() -> tuple[str, ...]:
    """Return what ``kartograf server`` answers to beside this computer's own names.

    The addresses of ``[nogat] gui`` that name a host (another may be a path of the
    same origin) and the entries of ``allowed_hosts``, as Tuga's layer takes them.
    """
    table = config_file().sections.get(APP, {}).get("gui")
    addresses = table.values() if isinstance(table, Mapping) else ()
    named = [a for a in addresses if isinstance(a, str) and _names_a_host(a)]
    allowed = resolve("allowed_hosts").value
    assert isinstance(allowed, tuple)  # LIST_KEYS resolve to tuples
    return (*named, *(host for host in allowed if host))


def _names_a_host(address: str) -> bool:
    """Say whether an address of a page has a host (``https://gamma.example/``)."""
    try:
        return bool(urlsplit(address.strip()).hostname)
    except ValueError:
        return False


@contextlib.contextmanager
def tuga_errors() -> Iterator[None]:
    """Raise an error of Tuga's settings and key files as ``ConfigError``.

    Its ``reason`` is kept; no message of Tuga holds a key.
    """
    from tuga import TugaError

    try:
        yield
    except TugaError as error:
        path = error.details.get("path")
        raise ConfigError(
            message("config.server_unusable", error=error.message),
            option=error.details.get("variable"),
            path=None if path is None else Path(str(path)),
            value=error.details.get("value"),
            reason=str(error.details["reason"]),
            hint=message("config.key_file_hint")
            if "value" not in error.details
            else None,
        ) from error


def _keys_dir() -> Path:
    """Return the directory of ``keys/``: ``NOGAT_CONFIG`` does not move it."""
    return Path(platformdirs.user_config_path(APP))


def client_keys() -> "ClientKeys | None":
    """Return the keys of the clients of ``kartograf server`` (AGI-6.13).

    The file is ``<config>/nogat/keys/kartograf-front.key``, else the one that
    ``KARTOGRAF_FRONT_KEY_FILE`` names: a line per key, the client's name, a space and
    64 hexadecimal digits. ``None`` without a file: the server then asks for no key.

    Raises
    ------
    ConfigError
        ``KARTOGRAF_FRONT_KEY`` is set (``credential_in_environment``), the variable of
        the file is blank or the file cannot be used. No message holds a key.
    """
    import tuga

    with tuga_errors():
        return tuga.client_keys(TOOL, directory=_keys_dir())


def credential_source(name: str) -> "CredentialSource":
    """Return the file of a credential of ``CREDENTIALS``, without reading it.

    Raises
    ------
    ConfigError
        The variable ``name`` is set (``credential_in_environment``) or
        ``<name>_FILE`` is blank (``key_file_unnamed``).
    """
    import tuga

    with tuga_errors():
        return tuga.credential_source(
            TOOL, CREDENTIALS[name], variable=name, directory=_keys_dir()
        )


def _credential(name: str) -> Credential:
    """Return where a credential of ``CREDENTIALS`` comes from (DEV-18.6)."""
    found = credential_source(name)
    return Credential(
        name,
        "missing" if found.source is None else "present",
        found.files,
        found.source,
        found.hidden is not None,
    )


def store_root() -> StoreRoot:
    """
    Return the default store root, its source and whether its marker exists.

    The read-only accessor of the default root that every Nogat producer
    exposes alike (DEV-19.2). It resolves the setting ``root`` by the order of
    DEV-18.1, as ``get_config`` does, and looks for one file, the marker. It
    never creates, lists or measures anything, so the cost does not grow with
    the store (``get_config().store`` measures the size).

    Returns
    -------
    StoreRoot
        ``root``, ``source`` (``default``, ``env`` or ``file``), ``name`` (the
        variable or the table) and ``marker_exists``.

    Examples
    --------
    >>> default = store_root()
    >>> default.marker_exists in (True, False)
    True
    """
    setting = resolve("root")
    root = Path(str(setting.value))
    return StoreRoot(root, setting.source, setting.name, (root / MARKER).is_file())


def resolve_root(root: str | os.PathLike[str] | None) -> Path:
    """
    Return the store root of a call: the one it names, else the default root.

    The default is ``store_root()`` (DEV-19.2): ``KARTOGRAF_ROOT``, ``[kartograf]
    root`` of ``nogat.toml``, else ``<data_dir>/kartograf``. Every entry point
    that writes or reads the store resolves its ``root`` here, so a call without
    one never fails for the lack of it.

    Parameters
    ----------
    root : str or os.PathLike or None
        The store the caller names (``--root``, the argument ``root``); None for
        none.

    Returns
    -------
    pathlib.Path
        ``root`` as given (a relative path stays relative to the working
        directory), or the default root (absolute).

    Raises
    ------
    ValidationError
        ``root`` is an empty string (``details.option`` is ``root``).

    Examples
    --------
    >>> resolve_root("data").as_posix()
    'data'
    """
    if root is None:
        return store_root().root
    if not os.fspath(root):
        raise ValidationError(message("config.empty_root"), option="root")
    return Path(root)


def debug() -> bool:
    """Return whether ``KARTOGRAF_DEBUG`` (or ``debug`` of the file) is on."""
    return bool(resolve("debug").value)


def log_level() -> tuple[int, bool]:
    """Return the level of the log records on stderr and whether the user set it."""
    setting = resolve("log_level")
    level: int = getattr(logging, str(setting.value).upper())
    return level, setting.source != "default"


def human_language(explicit: str | None = None) -> Lang:
    """Return the language of the output for people (AGI-9.2, DEV-18.1).

    Parameters
    ----------
    explicit : str, optional
        The language of the command line (``--lang``); the first of the layers.
        A value that is no language is ignored (the parser of the CLI refuses it).

    Returns
    -------
    {"pl", "en"}
        ``explicit``, else the setting ``lang`` (``KARTOGRAF_LANG``,
        ``NOGAT_LANG``, ``nogat.toml``), else ``pl``. A setting that is not valid
        counts as ``pl`` here; ``check_config`` reports it.
    """
    chosen = explicit.strip().lower() if explicit is not None else None
    if chosen in LANGUAGES:
        return "en" if chosen == "en" else "pl"
    return "en" if resolve("lang").value == "en" else "pl"


def check_config() -> None:
    """
    Reject settings that exist but cannot be used.

    Raises
    ------
    ConfigError
        ``nogat.toml`` is unreadable, not UTF-8 text, not valid TOML, has a
        section that is not a table, or ``NOGAT_CONFIG`` names a file that does
        not exist (``details.path``); or a setting has a value that is not
        valid (``details.option``, ``details.value``). Either way
        ``details.reason`` is ``invalid_config``.
    """
    file = config_file()
    if file.error is not None:
        raise ConfigError(
            message("config.file_unusable", path=file.path, error=file.error),
            option=CONFIG_ENV if file.source == CONFIG_ENV else CONFIG_FILENAME,
            path=file.path,
        )
    for key in KEYS:
        setting = resolve(key)
        if setting.error is not None:
            found = lookup(key)
            assert found is not None
            raise ConfigError(
                message("config.setting_invalid", error=setting.error),
                option=found.name if found.source == "env" else f"{found.name} {key}",
                value=str(found.value),
                allowed=_WORDS.get(key),
                path=file.path if found.source == "file" else None,
            )


def _tree_size(root: Path) -> int:
    """Return the bytes of the files below ``root``; a hard-linked file counts once."""
    total = 0
    seen: set[tuple[int, int]] = set()
    pending = [root]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):
                        # On Windows DirEntry.stat() leaves st_nlink, st_ino and
                        # st_dev at 0; only os.stat() reads them there.
                        info = (
                            os.stat(entry.path, follow_symlinks=False)
                            if os.name == "nt"
                            else entry.stat(follow_symlinks=False)
                        )
                        if info.st_nlink > 1:
                            identity = (info.st_dev, info.st_ino)
                            if identity in seen:
                                continue
                            seen.add(identity)
                        total += info.st_size
        except OSError:
            continue  # a directory that vanished or cannot be listed
    return total


def get_config() -> Config:
    """
    Report the settings in force and where each comes from (DEV-18.6).

    The command-line options of a call apply to that call only and are not
    part of the report: it shows what the environment and ``nogat.toml`` give.
    A settings file that cannot be used is reported (``config_file.error``)
    instead of raised, so the report can be used to repair it. A credential in the
    environment that belongs in a key file is raised (DEV-13.1).

    Returns
    -------
    Config
        The document ``kartograf-config/1``: ``config_file``, ``settings``,
        ``credentials`` (where each comes from, never the value) and
        ``store`` (the root with its source, existence and size).

    Raises
    ------
    ConfigError
        A variable that would hold a credential is set, or its ``_FILE`` is blank.

    Examples
    --------
    >>> report = get_config()
    >>> report.store.root == report.keys["root"].value
    True
    """
    from kartograf import __version__  # the package imports this module

    file = config_file()
    keys = {key: resolve(key) for key in KEYS}
    ignored = tuple(
        IgnoredKey(
            key,
            "credential"
            if {key.upper(), f"{PREFIX}{key.upper()}"} & {*CREDENTIALS}
            else "unknown",
        )
        for key in file.sections.get(TOOL, {})
        if key not in KEYS
    )
    root = keys["root"]
    path = Path(str(root.value))
    exists = path.is_dir()
    return Config(
        version=__version__,
        config_file=ConfigFileInfo(
            file.path, file.source, file.exists, file.error, ignored
        ),
        keys=keys,
        credentials=tuple(_credential(name) for name in CREDENTIALS),
        store=StoreInfo(
            root=path,
            source=root.source,
            name=root.name,
            exists=exists,
            size_bytes=_tree_size(path) if exists else None,
        ),
    )
