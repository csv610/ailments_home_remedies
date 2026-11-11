# Home Remedies and Self-Care for Common Ailments

An independent general self-care reference for common symptoms, minor injuries, and medicine safety in India.

## Files

- `home_remedies.pdf` is the reviewed 495-page release candidate.
- `home_remedies.tex` is the LaTeX entry point.
- `chapters/`, `frontmatter/`, and `appendices/` contain the book source.
- `release_review.md` summarizes the final editorial and build review.

## Build

Build with a LaTeX distribution that includes `pdflatex` and `makeindex`:

```sh
pdflatex -interaction=nonstopmode home_remedies.tex
makeindex home_remedies.idx
pdflatex -interaction=nonstopmode home_remedies.tex
pdflatex -interaction=nonstopmode home_remedies.tex
```

The source loads the `booktabs`, `tabularx`, `microtype`, `xurl`, `hyperref`, and `tocloft` packages.

## Important

This book provides general educational information. It does not diagnose an illness or replace advice from a qualified health professional. For an emergency in India, call 112.
