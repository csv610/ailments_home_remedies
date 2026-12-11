"""Evidence-grounded section-by-section medical article generator using Agno + Ollama.

Requires: pip install -U agno ollama pydantic requests
Run: ollama pull medgemma:4b
     python med_article.py "Athlete's foot"

Research prototype: citations are limited to retrieved PubMed records. Review
medical content professionally before use.
"""
from __future__ import annotations

import argparse
import json
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import requests
from agno.agent import Agent
from agno.models.ollama import Ollama
from pydantic import BaseModel

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
SECTIONS = {
    "overview": "Definition, clinical significance, and pathophysiology",
    "subtypes": "Recognized subtypes, if any; distinguish accepted from proposed categories",
    "causes": "Causes, mechanisms, and risk factors, clearly distinguished",
    "symptoms": "Signs, symptoms, and presentation",
    "differential_diagnosis": "Important alternative diagnoses and distinguishing findings",
    "diagnostic_tests": "Clinical examination, diagnostic tests, and indications; avoid unnecessary testing",
    "home_remedies": "Evidence-supported self-care and its limitations; unsafe practices to avoid",
    "otc_medication": "Generic OTC medications in India, indications, limitations, and safety; do not guess legal status or brands",
    "herbal_ayurvedic": "Traditional approaches, quality of evidence, safety and interaction concerns; no unproven efficacy claims",
    "prevention": "Evidence-based preventive actions",
    "when_to_see_doctor": "Routine, urgent, and emergency indications for professional care",
    "special_populations": "Children, pregnancy, older adults, and relevant comorbidities where applicable",
    "epidemiology": "Prevalence and risk distribution only when sourced; otherwise acknowledge insufficient data",
}

class Source(BaseModel):
    pmid: str
    title: str
    journal: str = ""
    year: str = ""
    abstract: str = ""
    url: str

def pubmed_search(topic: str, limit: int = 12) -> list[Source]:
    """Fetch actual PubMed records. Metadata verified by NCBI; claims are not."""
    session = requests.Session()
    search = session.get(f"{EUTILS}/esearch.fcgi", params={
        "db": "pubmed", "term": f'({topic}) AND (guideline[pt] OR systematic review[pt] OR review[pt])',
        "retmax": limit, "retmode": "json", "sort": "relevance", "tool": "agno_medical_articles",
    }, timeout=25)
    search.raise_for_status()
    ids = search.json()["esearchresult"]["idlist"]
    if not ids:
        return []
    time.sleep(0.4)  # NCBI rate courtesy
    fetched = session.get(f"{EUTILS}/efetch.fcgi", params={
        "db": "pubmed", "id": ",".join(ids), "retmode": "xml", "tool": "agno_medical_articles",
    }, timeout=35)
    fetched.raise_for_status()
    root = ET.fromstring(fetched.content)
    sources = []
    for article in root.findall(".//PubmedArticle"):
        pmid = article.findtext(".//MedlineCitation/PMID")
        if not pmid:
            continue
        title_node = article.find(".//ArticleTitle")
        title = "".join(title_node.itertext()) if title_node is not None else ""
        abstracts = [" ".join(a.itertext()) for a in article.findall(".//Abstract/AbstractText")]
        year = article.findtext(".//PubDate/Year") or article.findtext(".//DateCompleted/Year") or ""
        sources.append(Source(pmid=pmid, title=title, journal=article.findtext(".//Journal/Title") or "",
                              year=year, abstract=" ".join(abstracts)[:5000],
                              url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"))
    return sources


def evidence_packet(sources: list[Source]) -> str:
    """Format retrieved records for the section agents."""
    return json.dumps(
        [source.model_dump(include={"pmid", "title", "year", "abstract"}) for source in sources],
        ensure_ascii=False,
    )


def make_agent(name: str, role: str, model_id: str) -> Agent:
    return Agent(name=name, model=Ollama(id=model_id, api_key=None,
                                        options={"num_ctx": 12288, "num_predict": 2048}),
                 instructions=[role, "Use only the supplied PubMed evidence. Cite claims as [PMID:12345].",
                               "Do not invent sources, drug status, brands, or doses. State when evidence is missing.",
                               "Write for an Indian general audience; avoid individualized diagnosis."],
                 markdown=False)


def assemble_markdown(topic: str, sections: dict[str, str], sources: list[Source]) -> str:
    lines = [f"# {topic}", ""]
    for name, text in sections.items():
        lines.extend([f"## {name.replace('_', ' ').title()}", "", text.strip(), ""])
    lines.extend(["## References", ""])
    lines.extend(f"- PMID:{s.pmid}. {s.title}. {s.journal} ({s.year}). {s.url}" for s in sources)
    return "\n".join(lines) + "\n"


def generate(topic: str, model_id: str, outdir: Path) -> dict[str, Any]:
    outdir.mkdir(parents=True, exist_ok=True)
    sources = pubmed_search(topic)
    if not sources:
        raise RuntimeError("No PubMed evidence retrieved; refusing unsupported article generation")
    packet = evidence_packet(sources)
    (outdir / "retrieved_sources.json").write_text(
        json.dumps([s.model_dump() for s in sources], indent=2, ensure_ascii=False), encoding="utf-8")

    sections: dict[str, str] = {}
    for name, scope in SECTIONS.items():
        agent = make_agent(name.replace('_', ' ').title(), f"Write the article section: {scope}.", model_id)
        prompt = (f"Topic: {topic}\nSection: {scope}\nEvidence (cite relevant PMIDs):\n{packet}\n"
                  "Return only the section text. Cite each factual medical claim with a relevant PMID. "
                  "Say when the supplied evidence does not support a claim.")
        content = agent.run(prompt).content
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(f"The {name} agent returned no text")
        sections[name] = content.strip()
        print(f"Generated {name}")

    article = assemble_markdown(topic, sections, sources)
    result = {"topic": topic, "sources": [s.model_dump() for s in sources], "sections": sections}
    (outdir / "article.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (outdir / "article.md").write_text(article, encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("topic")
    parser.add_argument("--model", default="medgemma:4b")
    parser.add_argument("--out", default="medical_article_output")
    args = parser.parse_args()
    result = generate(args.topic, args.model, Path(args.out))
    print(json.dumps({"topic": result["topic"], "sections": len(result["sections"]), "output": args.out}, indent=2))

if __name__ == "__main__":
    main()
