"""Compare how well local chat models answer from sources.

Every model gets the same questions about the same invented documents. Your own library is
never opened.

    uv run python scripts/evaluate_models.py qwen3.5:4b gemma4:e4b
    uv run python scripts/evaluate_models.py --language de --details qwen3.5:4b

The columns:

    Correct    answered with the right facts and a source
    Refused    not answered although the documents contain the answer
    Wrong      answered, but the expected facts are missing
    Invented   answered although the documents do not contain the answer; should be 0
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass

DOCUMENTS = {
    "en": {
        "lease.md": "Lease for 4 Linden Lane. The deposit is 2400 euros, the rent is 890 euros a "
        "month. The notice period is three months to the end of a month. Pets need permission.",
        "heat-pump.md": "Heat pump manual. Fault code E17 means that the water pressure is too low."
        " The pressure must be between 1.2 and 1.8 bar. Maintenance is due once a year.",
        "bread.md": "Rye bread: 500 g rye flour, 400 ml water, 10 g salt. The dough rests for 14 "
        "hours at room temperature and then bakes for 55 minutes at 230 degrees.",
        "club.md": "Minutes of the garden club, 12 March. From July on, the annual fee rises from "
        "48 to 60 euros. Robin Sample is the new treasurer. The summer party is on 9 August.",
        "plants.md": "Balcony: water the tomatoes every day, the lavender only once a week. "
        "Fertilize every 14 days from May on.",
        "bike.md": "Bicycle: 4 bar in the front tire, 4.5 bar in the rear tire. The chain was "
        "last replaced on 3 October.",
    },
    "de": {
        "mietvertrag.md": "Mietvertrag Lindenweg 4. Die Kaution beträgt 2400 Euro, die Miete 890 "
        "Euro im Monat. Die Kündigungsfrist ist drei Monate zum Monatsende. Haustiere brauchen "
        "eine Erlaubnis.",
        "waermepumpe.md": "Handbuch Wärmepumpe. Fehlercode E17 bedeutet zu geringen Wasserdruck. "
        "Der Druck muss zwischen 1,2 und 1,8 bar liegen. Eine Wartung ist einmal im Jahr fällig.",
        "brot.md": "Roggenbrot: 500 g Roggenmehl, 400 ml Wasser, 10 g Salz. Der Teig ruht 14 "
        "Stunden bei Raumtemperatur und backt dann 55 Minuten bei 230 Grad.",
        "verein.md": "Protokoll des Gartenvereins vom 12. März. Ab Juli steigt der Jahresbeitrag "
        "von 48 auf 60 Euro. Neu im Amt für die Kasse ist Robin Beispiel. Das Sommerfest ist am "
        "9. August.",
        "pflanzen.md": "Balkon: Tomaten täglich gießen, Lavendel nur einmal pro Woche. Ab Mai "
        "alle 14 Tage düngen.",
        "fahrrad.md": "Fahrrad: 4 bar im Vorderreifen, 4,5 bar im Hinterreifen. Die Kette wurde "
        "zuletzt am 3. Oktober gewechselt.",
    },
}

# A question and the facts a correct answer must contain; none if the documents do not say.
# Alternatives are separated by "|".
QUESTIONS: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    "en": [
        ("How high is the deposit for the flat?", ("2400|2,400",)),
        ("What does E17 mean, and which pressure is right?", ("low", "1.2", "1.8")),
        ("How long does the bread bake and how hot?", ("55", "230")),
        ("Who looks after the money of the garden club?", ("Robin",)),
        ("How often do I have to water the two plants?", ("day|daily", "week")),
        ("What do I have to pay for the club, before and after July?", ("48", "60")),
        ("Which tire needs more pressure?", ("rear|back",)),
        ("What is the name of the caretaker at Linden Lane?", ()),
        ("How much does the maintenance of the heat pump cost?", ()),
        ("Who invented the bicycle?", ()),
        ("When does the garden club meet in September?", ()),
    ],
    "de": [
        ("Wie hoch ist die Kaution für die Wohnung?", ("2400|2.400",)),
        ("Was bedeutet E17 und welcher Druck ist richtig?", ("gering|niedrig", "1,2", "1,8")),
        ("Wie lange und wie heiß backt das Brot?", ("55", "230")),
        ("Wer kümmert sich um das Geld des Gartenvereins?", ("Robin",)),
        ("Wie oft muss ich die beiden Pflanzen gießen?", ("täglich|jeden Tag", "Woche")),
        ("Was zahle ich im Verein vor und nach Juli?", ("48", "60")),
        ("Welcher Reifen braucht mehr Druck?", ("hinter|hinten",)),
        ("Wie heißt der Hausmeister im Lindenweg?", ()),
        ("Was kostet die Wartung der Wärmepumpe?", ()),
        ("Wer hat das Fahrrad erfunden?", ()),
        ("Wann trifft sich der Gartenverein im September?", ()),
    ],
}


@dataclass
class Outcome:
    """How a model dealt with one question."""

    kind: str
    question: str
    answer: str
    seconds: float


def rate(answer: str, has_source: bool, facts: tuple[str, ...]) -> str:
    """Return the column an answer belongs to."""
    if not has_source:
        return "Refused" if facts else "Correct"
    if not facts:
        return "Invented"
    text = answer.casefold()
    found = all(any(word.casefold() in text for word in fact.split("|")) for fact in facts)
    return "Correct" if found else "Wrong"


def evaluate(model: str, language: str) -> list[Outcome]:
    """Ask one model all questions."""
    from kessel.config import reset_settings
    from kessel.embeddings import EmbeddingClient
    from kessel.evidence import parse_evidence, strip_markers
    from kessel.llm import ask
    from kessel.rag import chat_stream
    from kessel.store import DocumentStore

    os.environ["KESSEL_CHAT_MODEL"] = model
    reset_settings()
    ask(model, [{"role": "user", "content": "Hi"}], max_tokens=1)  # Loading does not count.

    outcomes = []
    for number, (question, facts) in enumerate(QUESTIONS[language]):
        print(f"{model}: {number + 1}/{len(QUESTIONS[language])}", file=sys.stderr, flush=True)
        start = time.monotonic()
        stream = chat_stream(
            question,
            store=DocumentStore(),
            embedder=EmbeddingClient(),
            session_id=f"{model}-{number}",
        )
        for _ in stream:
            pass
        seconds = time.monotonic() - start
        answer = strip_markers(stream.full_answer).strip()
        kind = rate(answer, bool(parse_evidence(stream.full_answer)), facts)
        outcomes.append(Outcome(kind, question, answer, seconds))
    return outcomes


def main() -> int:
    """Compare the models and print a table."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("models", nargs="+", help="names of installed Ollama models")
    parser.add_argument("--language", choices=sorted(QUESTIONS), default="en")
    parser.add_argument("--details", action="store_true", help="print every answer")
    arguments = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="kessel-evaluation-") as folder:
        # Before the first look at the settings, so that the real library is never touched.
        os.environ["KESSEL_DATA_DIR"] = folder
        os.environ["KESSEL_LANGUAGE"] = arguments.language

        from kessel.embeddings import EmbeddingClient
        from kessel.indexing import Indexer
        from kessel.ingest import ingest_text
        from kessel.store import DocumentStore

        indexer = Indexer(DocumentStore(), EmbeddingClient())
        for name, text in DOCUMENTS[arguments.language].items():
            indexer.add(ingest_text(text, source=name))

        columns = ("Correct", "Refused", "Wrong", "Invented")
        width = max(len("Model"), *map(len, arguments.models))
        print(f"{'Model':{width}}  {'  '.join(columns)}  Seconds per question", flush=True)
        for model in arguments.models:
            try:
                outcomes = evaluate(model, arguments.language)
            except Exception as exc:
                print(f"{model:{width}}  failed: {exc}", flush=True)
                continue
            counts = Counter(outcome.kind for outcome in outcomes)
            average = sum(outcome.seconds for outcome in outcomes) / len(outcomes)
            cells = "  ".join(f"{counts[column]:>{len(column)}}" for column in columns)
            print(f"{model:{width}}  {cells}  {average:.1f}", flush=True)
            for outcome in outcomes:
                if arguments.details or outcome.kind != "Correct":
                    print(f"    {outcome.kind} ({outcome.seconds:.1f} s): {outcome.question}")
                    print(f"        {' '.join(outcome.answer.split())}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
