"""Messages of the CLMS Auth Proxy."""

from kartograf.messages import Text

MESSAGES = {
    # ``auth.client``: why the proxy did not start. {error} is the last line of its
    # stderr.
    "proxy_not_started": Text(
        "the CLMS auth proxy cannot be started: {error}",
        "nie można uruchomić pośrednika CLMS: {error}",
    ),
    "proxy_stopped": Text(
        "the CLMS auth proxy stopped as it started (exit code {code}): {error}",
        "pośrednik CLMS zakończył się przy starcie (kod {code}): {error}",
    ),
    "proxy_slow": Text(
        "the CLMS auth proxy did not answer within {seconds} s",
        "pośrednik CLMS nie odpowiedział w ciągu {seconds} s",
    ),
    # ``auth.proxy``.
    # {file} is the place of the key file, never its content.
    "clms_credentials_unreadable": Text(
        "the CLMS credentials ({file}) cannot be read: {error}",
        "nie można odczytać danych CLMS ({file}): {error}",
    ),
    "clms_credentials_open": Text(
        "the file of the CLMS credentials ({file}) is open to others: set its mode to "
        "0600",
        "plik danych CLMS ({file}) jest dostępny dla innych: ustaw mu tryb 0600",
    ),
    "clms_credentials_bad_json": Text(
        "the CLMS credentials ({file}) are not valid JSON ({error})",
        "dane CLMS ({file}) nie są poprawnym JSON ({error})",
    ),
    "clms_credentials_bad_shape": Text(
        "the CLMS credentials ({file}) must be a JSON object with the fields "
        "client_id and private_key",
        "dane CLMS ({file}) muszą być obiektem JSON z polami client_id i private_key",
    ),
}
