"""The reasons the collector writes, in the reader's language.

The collector, the CLI and the state speak English: a reason is stored once, logged, grepped and
matched against the advice of the Unreachable page. Only the page translates it, and only the
sentences it knows; the technical part (a credential's name, an SNMP outcome) is kept as it is.
An unknown sentence is shown unchanged, never dropped.
"""

from __future__ import annotations

import re

from snowth_my_net.snmp.credentials import NEIGHBOR_ONLY_SCOPED, NO_CREDENTIAL

# (a whole sentence, or a sentence with a part to keep, the key of its translation)
_SENTENCES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), key) for pattern, key in (
        (re.escape(NEIGHBOR_ONLY_SCOPED), "reason.neighbor_scoped"),
        (re.escape(NO_CREDENTIAL), "reason.no_credential"),
        (r"no answer \((?P<detail>.*)\)", "reason.no_answer"),
        (r"it announces no management address", "reason.no_mgmt"),
        (r"capabilities (?P<caps>\S+): a phone, a station or an endpoint is never polled",
         "reason.endpoint"),
        (r"discovery\.follow_neighbors is off", "reason.follow_off"),
        (r"outside discovery\.allowed", "reason.outside"),
        (r"excluded", "reason.excluded"),
        (r"disabled by the configuration", "reason.disabled"),
        (r"run_timeout reached before this device could be polled", "reason.run_timeout"),
    ))
# Words of an SNMP outcome, inside "no answer (…)": the rest of the detail stays technical.
_WORDS = (("timeout", "reason.word.timeout"),)


def say(text: str, t) -> str:
    """``text`` in the reader's language when it is a known sentence; else ``text``."""
    if not text or t.lang == "en":
        return text
    parts = text.split("; ")              # several reasons joined (one per address)
    if len(parts) > 1 and all(_known(part) for part in parts):
        return "; ".join(say(part, t) for part in parts)
    for pattern, key in _SENTENCES:
        found = pattern.fullmatch(text)
        if found is None:
            continue
        values = found.groupdict()
        if "caps" in values:
            values["caps"] = ", ".join(t(f"cap.{c}", default=c)
                                       for c in values["caps"].split(","))
        if "detail" in values:
            values["detail"] = _detail(values["detail"], t)
        return t(key, **values)
    return text


def _known(text: str) -> bool:
    return any(pattern.fullmatch(text) for pattern, _key in _SENTENCES)


def _detail(detail: str, t) -> str:
    if detail == NO_CREDENTIAL:
        return t("reason.no_credential")
    for word, key in _WORDS:
        detail = re.sub(rf"\b{word}\b", t(key), detail)
    return detail
