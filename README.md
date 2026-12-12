# Home Remedies and Self-Care for Common Ailments

An independent, India-focused health education project about common symptoms, minor injuries, self-care, and over-the-counter medicine safety. The repository includes a full-length LaTeX book, a separate collection of condition articles, and experimental local AI tools for drafting or answering health questions.

> **For information only.** This material is not a diagnosis or a substitute for advice from a qualified health professional. Seek professional care for urgent, severe, persistent, or worsening symptoms. In India, call **112** for emergencies.

## Contents

### Main book

- [`home_remedies.pdf`](home_remedies.pdf) — the current compiled book PDF (609 pages).
- [`home_remedies.tex`](home_remedies.tex) — LaTeX entry point.
- [`chapters/`](chapters/), [`frontmatter/`](frontmatter/), and [`appendices/`](appendices/) — book content and structure.
- [`images/`](images/) — illustrations included in the book.

The book covers common ailments, everyday health topics, emergency conditions, OTC medicines, and medicine–herb interactions. Its content is written for a general audience in India.

### Condition article collection

[`MayoClinicHomeRemedies/`](MayoClinicHomeRemedies/) is a separate LaTeX project with its own 129 chapter files, source Markdown, illustrations, and compiled PDF. Its build entry point is `MayoClinicHomeRemedies/mayo_remedies.tex`; it is independent of the main book.

### AI research prototypes

[`AIAgents/`](AIAgents/) contains Python command-line prototypes that use local Ollama models. `med_chat.py` generates structured self-care answers, while `med_agents.py` retrieves PubMed records and drafts a sectioned article. Generated medical content is experimental and requires qualified review before use.

## Build the main book

Use a LaTeX installation with `pdflatex`, `makeindex`, and these packages: `lmodern`, `amsmath`, `graphicx`, `pdflscape`, `capt-of`, `booktabs`, `tabularx`, `microtype`, `fullpage`, `xurl`, `hyperref`, `makeidx`, and `tocloft`.

From the repository root, run:

```sh
pdflatex -interaction=nonstopmode home_remedies.tex
makeindex home_remedies.idx
pdflatex -interaction=nonstopmode home_remedies.tex
pdflatex -interaction=nonstopmode home_remedies.tex
```

This creates or updates `home_remedies.pdf` and LaTeX auxiliary files in the repository root. Repeat the LaTeX passes after index generation so the table of contents, references, and index settle.

## Build the separate article collection

The article collection has its own LaTeX entry point and requires a LaTeX distribution capable of compiling `book` documents. From its directory:

```sh
cd MayoClinicHomeRemedies
pdflatex -interaction=nonstopmode mayo_remedies.tex
makeindex mayo_remedies.idx
pdflatex -interaction=nonstopmode mayo_remedies.tex
pdflatex -interaction=nonstopmode mayo_remedies.tex
```

## Run the AI prototypes

Python dependencies for the prototypes are listed in [`AIAgents/requirements.txt`](AIAgents/requirements.txt). Create and activate a virtual environment, install them, and ensure Ollama is installed and running. Pull a compatible model before use; the defaults are `medgemma1.5` for chat and `medgemma:4b` for article generation.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r AIAgents/requirements.txt
ollama pull medgemma1.5
ollama pull medgemma:4b
```

Run commands from the repository root:

```sh
python AIAgents/med_chat.py "What can cause a persistent cough?"
python AIAgents/med_agents.py "Athlete's foot"
```

The chat prototype optionally saves an answer with `--output path.md`. Article generation writes `article.md`, `article.json`, and `retrieved_sources.json` under `medical_article_output/` by default; use `--model` or `--out` to change the model or output directory. Article generation also needs internet access to retrieve PubMed records. Retrieved citations identify records; they do not independently verify the accuracy of generated medical claims.

## Repository notes

- The main book and article collection are separate publications with separate source trees and build commands.
- LaTeX auxiliary files are generated during compilation and are generally ignored by Git.
- The AI tools are research prototypes, not clinical decision support. Review outputs for accuracy, evidence quality, and local medicine guidance before sharing or acting on them.
