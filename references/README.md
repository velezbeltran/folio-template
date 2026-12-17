# Shared references for the textbook editor

With an editable install, place local PDF copies for the editor here.
Regular installations look in `~/.config/folio/references/`. Set
`FOLIO_REFERENCES` or the [references setting](../README.md#make-your-own-course)
to choose another library.
The mathematics guide uses Arnold’s *Ordinary Differential Equations* and
Williams’s *Probability with Martingales* as examples of exposition. Use
`Arnold.pdf` and `Williams.pdf` for those books. Folio works without either.

The editor sees the names of regular `.pdf` files directly inside this folder.
Its `read_reference` tool extracts up to two pages per call using Poppler.
For scanned pages, install Tesseract with English data. OCR can misread equations.

This library is shared across courses on this installation. Filenames and requested
excerpts can reach Codex. Keep private course material elsewhere. Git ignores
the local books. Back them up separately when moving the application.
