"""Messages of the user environment (``kartograf.config``): the root, the settings."""

from kartograf.messages import Text

MESSAGES = {
    # ``config``.
    "empty_root": Text(
        "root is empty: give the store directory or leave it out for the default store",
        "root jest pusty: podaj katalog magazynu albo pomiń go, aby użyć "
        "domyślnego magazynu",
    ),
    # ``config``: a settings file or a setting that cannot be used.
    "file_missing": Text("the file does not exist", "plik nie istnieje"),
    "file_not_utf8": Text("the file is not UTF-8 text", "plik nie jest tekstem UTF-8"),
    "file_unreadable": Text(
        "the file cannot be read: {error}", "nie można odczytać pliku: {error}"
    ),
    "file_invalid_toml": Text(
        "the file is not valid TOML: {error}",
        "plik nie jest poprawnym TOML: {error}",
    ),
    "section_not_table": Text("[{name}] is not a table", "[{name}] nie jest tabelą"),
    "directory_not_text": Text(
        "a directory must be a text", "katalog musi być tekstem"
    ),
    "lang_not_allowed": Text(
        "the language must be one of {allowed}",
        "język musi być jednym z: {allowed}",
    ),
    "log_level_not_allowed": Text(
        "the level must be one of {allowed}",
        "poziom musi być jednym z: {allowed}",
    ),
    "debug_not_flag": Text(
        "debug must be a flag: true, false, 1 or 0",
        "debug musi być flagą: true, false, 1 albo 0",
    ),
    "not_positive": Text(
        "the value must be a whole number of at least 1",
        "wartość musi być liczbą całkowitą nie mniejszą niż 1",
    ),
    "not_port": Text(
        "the value must be a TCP port, a whole number from 1 to 65535",
        "wartość musi być portem TCP, liczbą całkowitą od 1 do 65535",
    ),
    "not_addresses": Text(
        "the value must be IP addresses or networks (127.0.0.1, 192.0.2.0/24) or "
        "unix, a TOML list or joined by commas",
        "wartość musi być adresami albo sieciami IP (127.0.0.1, 192.0.2.0/24) albo "
        "unix, listą TOML albo oddzielone przecinkami",
    ),
    # ``config.tuga_errors``: a host, a credential or a key file of the server.
    "server_unusable": Text(
        "{error}", "Nie można użyć ustawienia albo klucza: {error}"
    ),
    "key_file_hint": Text(
        "Keys stand in files of mode 0600, never in a variable; kartograf config show "
        "names both places of each.",
        "Klucze są w plikach o trybie 0600, nigdy w zmiennej; kartograf config show "
        "podaje oba miejsca każdego z nich.",
    ),
    "not_names": Text(
        "the value must be host names (kartograf.example.org), a TOML list or joined "
        "by commas",
        "wartość musi być nazwami hostów (kartograf.example.org), listą TOML albo "
        "oddzielone przecinkami",
    ),
    "setting_error": Text("{name} {key}: {error}", "{name} {key}: {error}"),
    "file_unusable": Text(
        "The settings file {path} cannot be used: {error}",
        "Nie można użyć pliku ustawień {path}: {error}",
    ),
    "setting_invalid": Text(
        "The setting is not valid: {error}", "Ustawienie jest nieprawidłowe: {error}"
    ),
}
