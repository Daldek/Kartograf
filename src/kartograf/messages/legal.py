"""
Formulas that keep their wording in every language.

The attributions of the GUGiK licence, of the PGW Wody Polskie publication, of the
registers of the state territories (ADR-066) and of EMODnet (ADR-067) are stored in the
sidecar of every file, so a file must not depend on the language of the person or
program that wrote it. The Polish text is the English one by design (the guard test
allows it for this area only).
"""

from kartograf.messages import Text

_GUGIK_ATTRIBUTION = (
    "Dane: Glowny Urzad Geodezji i Kartografii (www.geoportal.gov.pl), "
    "art. 40a ust. 2 pkt 1 ustawy Prawo geodezyjne i kartograficzne"
)
# The source of the IIaPGW geodatabase and the reservation of its publication page
# (https://apgw.gov.pl/pl/III-cykl-materialy-do-pobrania, 2026-11-06; no licence named).
_PGW_ATTRIBUTION = (
    "Dane: PGW Wody Polskie, KZGW, IIaPGW (apgw.gov.pl); materialy pomocnicze, "
    "prawnie obowiazuja plany gospodarowania wodami ogloszone w Dzienniku Ustaw"
)
# The descriptor's text of CAMELS-PL (``list-sources``): the sidecar of a file carries
# the provider lines and the terms line of its release instead (DEV-20.7, DEV-20.12,
# ADR-062).
_CAMELS_ATTRIBUTION = (
    "CAMELS-PL (Brzezinska et al.), Zenodo, CC BY 4.0; catchment boundaries of the "
    "gauges of IMGW-PIB; the sidecar of a file carries the provider lines S, P and L "
    "and the terms line RD of its release"
)
# The descriptor's text of CAMELS-CZ, in the same way (ADR-076).
_CAMELS_CZ_ATTRIBUTION = (
    "CAMELS-CZ (Krejci, Nearing; CHMU), Zenodo, CC BY-NC 4.0; catchment boundaries of "
    "the gauges of CHMU; the sidecar of a file carries the provider lines C, CP and LC"
)
# The registers of the state territories (ADR-066), each in the words its licence asks
# for, read on 2026-12-08; the date a formula adds (the delivery month of the National
# Land Survey, the validity date of the Estonian data) is the file's: the day of
# ``downloaded_at``, the ``EKSPORT`` field of the Estonian file. ASCII: the Lithuanian,
# Latvian and Slovak letters are folded.
_MARU_ATTRIBUTION = "Haldus- ja asustusjaotus: Maa- ja Ruumiamet"
_MML_ATTRIBUTION = (
    "Contains data from the National Land Survey of Finland INSPIRE Administrative "
    "Units, CC BY 4.0"
)
_RC_ATTRIBUTION = "VI Registru centras, Adresu registras, CC BY 4.0"
_VZD_ATTRIBUTION = (
    "Valsts zemes dienests, Valsts adresu registra atvertie dati, CC BY 4.0"
)
_GKU_ATTRIBUTION = "GKU Bratislava, INSPIRE Spravne jednotky, CC BY 4.0"
# The descriptors' text of the sources of the seas (``list-sources``): the sidecar of a
# file carries the lines of its release instead (``kartograf.sources.sea``, ADR-067).
_EMODNET_ATTRIBUTION = (
    "EMODnet (https://emodnet.ec.europa.eu/en/), owned by the EU, CC BY 4.0; not for "
    "navigation; the sidecar of a file carries the citation of its release and the "
    "acknowledgement of EMODnet's data products"
)

MESSAGES = {
    "gugik_attribution": Text(_GUGIK_ATTRIBUTION, _GUGIK_ATTRIBUTION),
    "pgw_attribution": Text(_PGW_ATTRIBUTION, _PGW_ATTRIBUTION),
    "camels_attribution": Text(_CAMELS_ATTRIBUTION, _CAMELS_ATTRIBUTION),
    "camels_cz_attribution": Text(_CAMELS_CZ_ATTRIBUTION, _CAMELS_CZ_ATTRIBUTION),
    "maru_attribution": Text(_MARU_ATTRIBUTION, _MARU_ATTRIBUTION),
    "mml_attribution": Text(_MML_ATTRIBUTION, _MML_ATTRIBUTION),
    "rc_attribution": Text(_RC_ATTRIBUTION, _RC_ATTRIBUTION),
    "vzd_attribution": Text(_VZD_ATTRIBUTION, _VZD_ATTRIBUTION),
    "gku_attribution": Text(_GKU_ATTRIBUTION, _GKU_ATTRIBUTION),
    "emodnet_attribution": Text(_EMODNET_ATTRIBUTION, _EMODNET_ATTRIBUTION),
}
