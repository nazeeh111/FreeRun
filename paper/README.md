# When is failed work worth keeping?

[Paper](paper.pdf) · [LaTeX submission archive](source.tar.gz) · [Results and data dictionary](../results/README.md)

The study asks whether transferring checked outputs of failed attempts can
improve completion under a shared budget. It reports a comparison fixed before testing
at equal caps and a separate, post-hoc projection at equal average spending.

## Build from the archive

The archive contains only the LaTeX sources needed for the paper. It has a
single top-level document, `main.tex`. The equations, tables and bibliography
are typeset in LaTeX. There are no remote images, shell escapes, external
bibliography commands or model downloads.

From the repository root, install a current TeX distribution with Tectonic.
Use an empty output directory. Tectonic may need to fetch standard packages
on first use.

```sh
mkdir -p work/typeset/source
tar -xzf paper/source.tar.gz -C work/typeset/source
cd work/typeset/source
tectonic --keep-logs --outdir .. main.tex
```

The compiled file is `work/typeset/main.pdf` relative to the original checkout.
The source omits author and affiliation metadata.

## Rebuild the tables and package

From the checkout root with the engine and NumPy 2.3.5 installed, use the
[analysis procedure](../results/README.md#check-the-published-results) to
reconstruct all six generated table files into a separate directory. The
`observations`, `results`, `mechanism`, `equal-spend`, `resources` and
`discussion` files contain the accompanying text.

To package the current sources, run `python -m analysis.bundle`. The packager
walks the inputs of `main.tex`, checks references and labels, produces a
source-only archive with fixed entry metadata, then reads it back and checks
every byte. PDF metadata can vary between builds.
