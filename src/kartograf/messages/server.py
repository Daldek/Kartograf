"""Messages of ``kartograf server`` (``kartograf.server``): refusals, limits, start."""

from kartograf.messages import Text

MESSAGES = {
    # ``server.calls``: what the server refuses (ADR-063 decision 7).
    "writes_disabled": Text(
        "{command} only plans on this server: add ?check=true to get its plan; the "
        "server runs nothing and writes no data",
        "{command} na tym serwerze tylko planuje: dodaj ?check=true, aby dostać plan; "
        "serwer niczego nie uruchamia i nie zapisuje danych",
    ),
    "writes_disabled_hint": Text(
        "Run the command on your own machine, or generate its script with POST "
        "/api/v1/script/generate.",
        "Uruchom komendę na swoim komputerze albo wygeneruj jej skrypt: POST "
        "/api/v1/script/generate.",
    ),
    "run_option": Text(
        "{option} belongs to a run of {command}, which this server refuses: it only "
        "plans",
        "{option} należy do uruchomienia {command}, którego ten serwer odmawia: on "
        "tylko planuje",
    ),
    "check_not_switch": Text(
        "check must be true or false, not {value}",
        "check musi być true albo false, nie {value}",
    ),
    "path_option": Text(
        "{option} is a path ({role}): kartograf server takes no path from a client",
        "{option} to ścieżka ({role}): kartograf server nie przyjmuje ścieżek od "
        "klienta",
    ),
    "path_option_hint": Text(
        "Leave out {option}: the server plans a plain write into a new directory, and "
        "an area file is read only on your own machine (give the area with bbox or "
        "sheet).",
        "Pomiń {option}: serwer planuje zapis zwykłych plików do nowego katalogu, a "
        "plik obszaru jest czytany tylko na twoim komputerze (podaj obszar przez bbox "
        "albo sheet).",
    ),
    "path_in_line": Text(
        "the line of {command} names {option}, a file the server would read to plan "
        "it: kartograf server takes no path from a client",
        "linia {command} podaje {option}, plik, który serwer musiałby przeczytać, aby "
        "ją zaplanować: kartograf server nie przyjmuje ścieżek od klienta",
    ),
    "too_many_units": Text(
        "the plan has {count} units, more than the {limit} this server plans at once",
        "plan ma {count} jednostek, więcej niż {limit}, które ten serwer planuje naraz",
    ),
    "too_many_units_hint": Text(
        "Split the area, or plan on your own machine: kartograf <group> download ... "
        "--check.",
        "Podziel obszar albo zaplanuj na swoim komputerze: kartograf <grupa> download "
        "... --check.",
    ),
    # ``bounds``: what one call of the server may use.
    "too_many_sheets": Text(
        "the area or the sheet has more than {limit} sheets, the most this server "
        "takes at once",
        "obszar albo arkusz ma więcej niż {limit} arkuszy, tyle ten serwer przyjmuje "
        "naraz",
    ),
    "too_many_requests": Text(
        "the call needs more than {limit} requests to the sources or more than "
        "{seconds} s, the most this server gives it",
        "wywołanie wymaga ponad {limit} żądań do źródeł albo ponad {seconds} s, tyle "
        "ten serwer mu daje",
    ),
    "force_option": Text(
        "{option} asks the source again, which this server does not do for a client: "
        "its answers are at most {seconds} s old",
        "{option} pyta źródło ponownie, czego ten serwer nie robi dla klienta: jego "
        "odpowiedzi mają najwyżej {seconds} s",
    ),
    "force_option_hint": Text(
        "Leave out {option}, or run the command on your own machine.",
        "Pomiń {option} albo uruchom komendę na swoim komputerze.",
    ),
    "whole_country_plan": Text(
        "The plan of {product} for the whole country asks the source for the size of "
        "every package, which a public server does not do",
        "Plan {product} dla całego kraju pyta źródło o rozmiar każdej paczki, czego "
        "serwer publiczny nie robi",
    ),
    "whole_country_plan_hint": Text(
        "Run the command on your own machine (--check gives the plan), or give an "
        "area.",
        "Uruchom komendę na swoim komputerze (--check daje plan) albo podaj obszar.",
    ),
    "query_repeated": Text(
        "{name} is given {count} times in the query: give it once (an array as its "
        "values joined by ',')",
        "{name} podano {count} razy w zapytaniu: podaj raz (tablicę jako wartości "
        "rozdzielone ',')",
    ),
    # ``server.calls``: the limits per client (ADR-063 decision 8, DEV-15.9).
    "plan_limit": Text(
        "Too many plans: {limit} in {window} s from one client. Try again in "
        "{seconds} s.",
        "Zbyt wiele planów: {limit} w {window} s od jednego klienta. Spróbuj ponownie "
        "za {seconds} s.",
    ),
    "plan_limit_hint": Text(
        "Plan on your own machine, as often as you like: kartograf <group> download "
        "... --check.",
        "Planuj na swoim komputerze, bez limitu: kartograf <grupa> download ... "
        "--check.",
    ),
    "availability_limit": Text(
        "Too many availability reports: {limit} in {window} s from one client. Try "
        "again in {seconds} s.",
        "Zbyt wiele sprawdzeń dostępności: {limit} w {window} s od jednego klienta. "
        "Spróbuj ponownie za {seconds} s.",
    ),
    "availability_limit_hint": Text(
        "Ask on your own machine, as often as you like: kartograf <group> "
        "availability ...",
        "Sprawdzaj na swoim komputerze, bez limitu: kartograf <grupa> availability ...",
    ),
    # ``server.app``: the routes and the bodies.
    "not_served": Text(
        "{command} works on the store, cache or settings of its own machine: kartograf "
        "server does not serve it",
        "{command} działa na magazynie, cache albo ustawieniach swojego komputera: "
        "kartograf server jej nie udostępnia",
    ),
    "not_served_hint": Text(
        "Run kartograf {command} on your own machine.",
        "Uruchom kartograf {command} na swoim komputerze.",
    ),
    "unknown_route": Text(
        "kartograf server has no route {route}",
        "kartograf server nie ma ścieżki {route}",
    ),
    "unknown_route_hint": Text(
        "GET /api/v1/commands/list names the route of every command (rest); GET "
        "/api/v1/openapi.json describes them.",
        "GET /api/v1/commands/list podaje ścieżkę każdej komendy (rest); GET "
        "/api/v1/openapi.json je opisuje.",
    ),
    "method_not_allowed": Text(
        "{route} answers {allowed}, not {method}",
        "{route} odpowiada na {allowed}, nie na {method}",
    ),
    "query_in_post": Text(
        "{name} is given in the query: POST {route} takes its options in a JSON body "
        "(only check=true of a plan goes in the query)",
        "{name} podano w zapytaniu: POST {route} przyjmuje opcje w treści JSON (w "
        "zapytaniu jest tylko check=true planu)",
    ),
    "body_not_json": Text(
        "the body of the request is not JSON: {error}",
        "treść żądania nie jest JSON: {error}",
    ),
    "body_too_deep": Text(
        "the body of the request is nested too deep",
        "treść żądania jest zbyt głęboko zagnieżdżona",
    ),
    "body_timeout": Text(
        "the body of the request did not arrive in {seconds} s",
        "treść żądania nie dotarła w {seconds} s",
    ),
    "body_not_object": Text(
        "the body of POST {route} must be a JSON object of the options of {command}",
        "treść POST {route} musi być obiektem JSON z opcjami {command}",
    ),
    "body_too_large": Text(
        "the body of the request is larger than {limit} bytes",
        "treść żądania jest większa niż {limit} bajtów",
    ),
    "internal_error": Text(
        "kartograf server could not answer the request: its log has the cause",
        "kartograf server nie mógł odpowiedzieć na żądanie: przyczyna jest w jego "
        "dzienniku",
    ),
    # ``kartograf server`` on the command line (``kartograf.cli.server_cmd``).
    "cli_description": Text(
        "Serve the command catalog, the plans and the scripts over HTTP, read only "
        "(ADR-063): GET /api/v1/server, /api/v1/openapi.json, the API page "
        "/api/v1/docs/, /health and the route of every command (rest of kartograf "
        "commands list). It runs no download, writes no data and takes no path from a "
        "client; its plans are plans of a plain write into a new directory. Needs the "
        "extra server. With a file of its clients' keys (keys/kartograf-front.key, "
        "else KARTOGRAF_FRONT_KEY_FILE) every request but /health needs one. Settings "
        "(limits, hosts, trusted proxies): kartograf config show.",
        "Udostępnij katalog komend, plany i skrypty przez HTTP, tylko do odczytu "
        "(ADR-063): GET /api/v1/server, /api/v1/openapi.json, strona API "
        "/api/v1/docs/, /health i ścieżka każdej komendy (rest z kartograf commands "
        "list). Niczego nie pobiera, nie zapisuje danych i nie przyjmuje ścieżek od "
        "klienta; jego plany to plany zapisu zwykłych plików do nowego katalogu. "
        "Wymaga dodatku server. Z plikiem kluczy klientów (keys/kartograf-front.key, "
        "inaczej KARTOGRAF_FRONT_KEY_FILE) każde żądanie poza /health wymaga klucza. "
        "Ustawienia (limity, nazwy hosta, zaufane proxy): kartograf config show.",
    ),
    "cli_host": Text(
        "address to listen on (default 127.0.0.1: this computer only; behind a proxy "
        "keep it and set trusted_proxies)",
        "adres nasłuchu (domyślnie 127.0.0.1: tylko ten komputer; za proxy zostaw go "
        "i ustaw trusted_proxies)",
    ),
    "cli_port": Text(
        "TCP port (default: the setting port, 8065; 0 takes a free one, named in the "
        "record start)",
        "port TCP (domyślnie ustawienie port, 8065; 0 bierze wolny, podany w rekordzie "
        "start)",
    ),
    "cli_port_invalid": Text(
        "{value} is no TCP port: a whole number from 0 to 65535",
        "{value} to nie port TCP: liczba całkowita od 0 do 65535",
    ),
    "cli_epilog": Text(
        "Examples:\n"
        "  kartograf server\n"
        "  kartograf server --port 8070\n"
        "  curl -s http://127.0.0.1:8065/api/v1/server",
        "Przykłady:\n"
        "  kartograf server\n"
        "  kartograf server --port 8070\n"
        "  curl -s http://127.0.0.1:8065/api/v1/server",
    ),
    "port_in_use": Text(
        "port {port} of {host} is in use",
        "port {port} na {host} jest zajęty",
    ),
    "port_in_use_hint": Text(
        "Stop the program that uses it or choose another port with --port.",
        "Zatrzymaj program, który go używa, albo wybierz inny port przez --port.",
    ),
    "invalid_host": Text(
        "cannot listen on {host}: {error}",
        "nie można nasłuchiwać na {host}: {error}",
    ),
    "missing_extra": Text(
        "kartograf server needs the extra {extra} (Starlette and uvicorn): {error}",
        "kartograf server wymaga dodatku {extra} (Starlette i uvicorn): {error}",
    ),
}
