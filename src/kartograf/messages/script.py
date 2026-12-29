"""Messages of ``kartograf script generate``: the scripts of a request (ADR-063).

The texts of a script are English, as the rest of its document (AGI-9.2). A text
the script prints when it runs is put in double quotes, where the shell expands the
``${name}`` it is given as a value; such a text holds no ``"``, ``$``, backtick or
backslash of its own (``tests/unit/test_script.py`` checks it).
"""

from kartograf.messages import Text

MESSAGES = {
    # --- the arguments ------------------------------------------------------------
    "give_shell": Text(
        "Give the shell of the script (--shell): bash or powershell",
        "Podaj powłokę skryptu (--shell): bash albo powershell",
    ),
    "unknown_shell": Text(
        "Unknown shell {shell!r} (--shell): bash or powershell",
        "Nieznana powłoka {shell!r} (--shell): bash albo powershell",
    ),
    "give_command_or_plan": Text(
        "Give the line of a data command (--command) or, for a direct script, its "
        "plan (--plan)",
        "Podaj linię komendy danych (--command) albo, dla skryptu bezpośredniego, jej "
        "plan (--plan)",
    ),
    "command_and_plan": Text(
        "--command and --plan exclude each other: give the line or its plan",
        "--command i --plan wykluczają się: podaj linię albo jej plan",
    ),
    "plan_needs_direct": Text(
        "--plan makes a direct script only: add --direct, or give the line "
        "(--command) for the Kartograf script",
        "--plan daje tylko skrypt bezpośredni: dodaj --direct albo podaj linię "
        "(--command) dla skryptu Kartografa",
    ),
    "target_needs_direct": Text(
        "--target is the directory of a direct script: add --direct (the Kartograf "
        "script writes where its line says)",
        "--target to katalog skryptu bezpośredniego: dodaj --direct (skrypt "
        "Kartografa zapisuje tam, gdzie mówi jego linia)",
    ),
    "bad_target": Text(
        "--target {target!r} is no directory a script can name: it is empty or "
        "holds a control character",
        "--target {target!r} nie jest katalogiem, który skrypt może nazwać: jest "
        "pusty albo zawiera znak sterujący",
    ),
    "not_a_plan": Text(
        "--plan is a plan kartograf-plan/1, got {got}",
        "--plan to plan kartograf-plan/1, otrzymano {got}",
    ),
    "not_a_data_command": Text(
        "--command: {command} is no data command; a script runs or downloads the "
        "data of one of: {data_commands}",
        "--command: {command} nie jest komendą danych; skrypt uruchamia albo pobiera "
        "dane jednej z: {data_commands}",
    ),
    "development_version": Text(
        "Kartograf {version} is no release and its commit is not known: a script "
        "that installs Kartograf pins a tag or a commit",
        "Kartograf {version} nie jest wydaniem, a jego commit nie jest znany: skrypt "
        "instalujący Kartografa przypina tag albo commit",
    ),
    "development_version_hint": Text(
        "Generate the script with a released Kartograf or one installed from a "
        "commit, or give the command line or a direct script (--direct)",
        "Wygeneruj skrypt Kartografem wydanym albo zainstalowanym z commita, albo "
        "użyj linii komendy lub skryptu bezpośredniego (--direct)",
    ),
    "no_direct_files": Text(
        "No file of the plan can be downloaded directly ({count} left out: "
        "{reasons}): use the Kartograf script (without --direct)",
        "Żadnego pliku planu nie da się pobrać bezpośrednio (pominięte: {count}, "
        "{reasons}): użyj skryptu Kartografa (bez --direct)",
    ),
    "plan_without_fetch": Text(
        "--plan: the plan does not say where {name} comes from (written by Kartograf "
        "{version}): make the plan again",
        "--plan: plan nie mówi, skąd pochodzi {name} (zapisał go Kartograf "
        "{version}): utwórz plan ponownie",
    ),
    "plan_file_name": Text(
        "--plan: {name!r} is no plain file name",
        "--plan: {name!r} nie jest prostą nazwą pliku",
    ),
    "plan_url": Text(
        "--plan: the URL {url!r} of {name} is no https URL",
        "--plan: URL {url!r} pliku {name} nie jest adresem https",
    ),
    "plan_address": Text(
        "--plan: {url!r} of {name} is no address of a source Kartograf knows; make the "
        "plan with Kartograf (--check), or give the line (--command)",
        "--plan: {url!r} pliku {name} nie jest adresem źródła, które Kartograf zna; "
        "zrób plan Kartografem (--check) albo podaj linię (--command)",
    ),
    "home_target": Text(
        "The target {target!r} is the home directory or one above it: name a "
        "directory of its own for the files, for example ~/dem",
        "Cel {target!r} to katalog domowy albo katalog nad nim: podaj osobny katalog "
        "na pliki, na przykład ~/dem",
    ),
    "plan_sha256": Text(
        "--plan: the SHA-256 {sha256!r} of {name} is not 64 hexadecimal digits",
        "--plan: SHA-256 {sha256!r} pliku {name} to nie 64 cyfry szesnastkowe",
    ),
    # --- the header of a script ---------------------------------------------------
    "generated": Text(
        "Generated by kartograf script generate (Kartograf {version}).",
        "Wygenerowany przez kartograf script generate (Kartograf {version}).",
    ),
    "kartograf_runs": Text(
        "It runs this command with Kartograf {version}:",
        "Uruchamia tę komendę Kartografem {version}:",
    ),
    "kartograf_steps": Text(
        "It stops when uv is missing, installs Kartograf {version} with uv tool "
        "install when kartograf is missing, and runs the command with uvx when "
        "another version of Kartograf is installed, which it leaves as it is. "
        "Kartograf's retries, checks, sidecars, store and ATTRIBUTION.txt apply.",
        "Zatrzymuje się, gdy brak uv, instaluje Kartografa {version} przez uv tool "
        "install, gdy brak kartograf, i uruchamia komendę przez uvx, gdy jest "
        "zainstalowana inna wersja Kartografa, której nie zmienia. Działają "
        "ponawiania, kontrole, pliki boczne, magazyn i ATTRIBUTION.txt Kartografa.",
    ),
    "kartograf_steps_commit": Text(
        "It stops when uv is missing and runs the command with uvx, which builds "
        "Kartograf from its commit {commit}; an installed Kartograf stays as it is "
        "and is not used, for the number of a development version does not tell its "
        "commit. Kartograf's retries, checks, sidecars, store and ATTRIBUTION.txt "
        "apply.",
        "Zatrzymuje się, gdy brak uv, i uruchamia komendę przez uvx, który buduje "
        "Kartografa z commita {commit}; zainstalowany Kartograf zostaje bez zmian "
        "i nie jest używany, bo numer wersji rozwojowej nie mówi, z którego jest "
        "commita. Działają ponawiania, kontrole, pliki boczne, magazyn "
        "i ATTRIBUTION.txt Kartografa.",
    ),
    "kartograf_keys": Text(
        "It stops when nogat's configuration directory has no {files:join}, "
        "{variables:join} names no other file and, on macOS, the Keychain has no "
        "key either: the data need your key of the source. The script reads no key "
        "and writes none.",
        "Zatrzymuje się, gdy w katalogu konfiguracji nogat nie ma {files:join}, "
        "{variables:join} nie wskazuje innego pliku, a na macOS nie ma klucza "
        "także w Keychain: dane wymagają twojego klucza źródła. Skrypt nie czyta ani "
        "nie zapisuje żadnego klucza.",
    ),
    "direct_command": Text(
        "It downloads the files of the plan of this command, checked {checked_at}:",
        "Pobiera pliki planu tej komendy, sprawdzonego {checked_at}:",
    ),
    "direct_plan": Text(
        "It downloads the files of the plan checked {checked_at} by Kartograf "
        "{version}.",
        "Pobiera pliki planu sprawdzonego {checked_at} przez Kartografa {version}.",
    ),
    "direct_does": Text(
        "Each file comes from its source with {tool} into the target directory "
        "under its plain name; its size is checked where the plan knows it and its "
        "SHA-256 where the registry pins it, and ATTRIBUTION.txt gets the lines of "
        "the sources of the files. A file that is already there stays; run this script "
        "with {force} to replace it.",
        "Każdy plik przychodzi ze swojego źródła przez {tool} do katalogu docelowego "
        "pod prostą nazwą; jego rozmiar jest sprawdzany, gdzie zna go plan, a SHA-256, "
        "gdzie przypina je rejestr, a ATTRIBUTION.txt dostaje linie źródeł plików. "
        "Plik, który już tam jest, zostaje; uruchom ten skrypt z {force}, aby go "
        "zastąpić.",
    ),
    "direct_does_not": Text(
        "Unlike Kartograf it has no retries or backoff, no format checks, no "
        "sidecars kartograf-meta/1, no store or versions, and no cutout, merge or "
        "reprojection.",
        "W odróżnieniu od Kartografa nie ma ponawiań ani odstępów, kontroli formatu, "
        "plików bocznych kartograf-meta/1, magazynu ani wersji, wycinania, scalania "
        "ani przeliczania układów.",
    ),
    "direct_left_out": Text(
        "Left out, {count} {count:plural(file|files)}:",
        "Pominięte, {count} {count:plural(plik|pliki|plików)}:",
    ),
    "left_out_file": Text(
        "{name} ({unit}): {why}",
        "{name} ({unit}): {why}",
    ),
    # --- why a direct script leaves a file out (the reasons of ``left_out``) --------
    "why_credentials": Text(
        "its source needs a key exchange only Kartograf makes; use the Kartograf "
        "script",
        "jego źródło wymaga wymiany klucza, którą robi tylko Kartograf; użyj skryptu "
        "Kartografa",
    ),
    "why_built": Text(
        "Kartograf builds it (a cutout, an unpacked, merged or reprojected file, a "
        "member of an archive), no URL serves it; use the Kartograf script",
        "Kartograf go buduje (wycinek, plik rozpakowany, scalony albo przeliczony, "
        "składnik archiwum), żaden URL go nie podaje; użyj skryptu Kartografa",
    ),
    "why_feed_not_cached": Text(
        "its URL is in an ATOM feed the plan did not read; plan again where the "
        "metadata cache holds the feed, or use the Kartograf script",
        "jego URL jest w kanale ATOM, którego plan nie czytał; zaplanuj ponownie tam, "
        "gdzie cache metadanych ma ten kanał, albo użyj skryptu Kartografa",
    ),
    "why_unknown_address": Text(
        "its URL or its name is of no source Kartograf knows; use the Kartograf script",
        "jego URL albo nazwa nie należy do źródła, które Kartograf zna; użyj skryptu "
        "Kartografa",
    ),
    "why_check_failed": Text(
        "its source could not be checked when the plan was made; plan again",
        "nie udało się sprawdzić jego źródła przy tworzeniu planu; zaplanuj ponownie",
    ),
    "why_no_url": Text(
        "the plan names no URL of it (its source listed none when the plan was made); "
        "plan again or use the Kartograf script",
        "plan nie podaje jego URL (źródło nie wymieniało żadnego przy tworzeniu "
        "planu); zaplanuj ponownie albo użyj skryptu Kartografa",
    ),
    "why_conflict": Text(
        "a conflict of its target ({reason})",
        "konflikt celu ({reason})",
    ),
    # --- what a script prints when it runs ----------------------------------------
    "uv_missing": Text(
        "uv is missing: install it ({guide}) and run this script again.",
        "Brak uv: zainstaluj go ({guide}) i uruchom ten skrypt ponownie.",
    ),
    "key_missing": Text(
        "There is no {file} in nogat's configuration directory and {variable} is not "
        "set: the data of this command need your key of the source.",
        "Nie ma {file} w katalogu konfiguracji nogat i nie ustawiono {variable}: dane "
        "tej komendy wymagają twojego klucza źródła.",
    ),
    "curl_missing": Text(
        "curl is missing: install it and run this script again.",
        "Brak curl: zainstaluj go i uruchom ten skrypt ponownie.",
    ),
    "downloading": Text(
        "Downloading {name}",
        "Pobieranie {name}",
    ),
    "size_differs": Text(
        "{name}: {actual} bytes downloaded, the plan says {size}",
        "{name}: pobrano {actual} bajtów, plan mówi {size}",
    ),
    "sha256_differs": Text(
        "{name}: its SHA-256 is not the one the registry pins, {sha256}",
        "{name}: jego SHA-256 nie jest tym, które przypina rejestr, {sha256}",
    ),
    "one_argument": Text(
        "The only argument is {flag}: replace the files that are already there.",
        "Jedynym argumentem jest {flag}: zastąp pliki, które już tam są.",
    ),
    "target_is_home": Text(
        "{target} is your home directory: run this script in a directory of its own.",
        "{target} to twój katalog domowy: uruchom ten skrypt w osobnym katalogu.",
    ),
    "already_there": Text(
        "{name} is already there and stays as it is",
        "{name} już tam jest i zostaje bez zmian",
    ),
    "downloaded": Text(
        "Into {target}: {fetched} downloaded, {kept} already there",
        "Do {target}: pobrano {fetched}, już było {kept}",
    ),
    "kept": Text(
        "To replace the files that were there, run this script with {flag}.",
        "Aby zastąpić pliki, które już były, uruchom ten skrypt z {flag}.",
    ),
}
