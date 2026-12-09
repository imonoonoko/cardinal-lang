# Editor support for `.cardl`

## VS Code

`editors/vscode/` is a minimal VS Code extension that registers the
Cardinal language and its TextMate grammar
(`syntaxes/cardinal.tmLanguage.json`, scope `source.cardinal`).

To try it without packaging: open the `editors/vscode` folder in VS Code
and press F5 (Run Extension Development Host), then open any `.cardl`
file. To install it permanently, package it with `vsce package` and
install the resulting `.vsix`, or copy the folder into your VS Code
extensions directory.

## Verification

The grammar has been verified with the real TextMate engine
(vscode-textmate + vscode-oniguruma, the libraries VS Code itself
uses): it loads without errors and tokenizes all 35 `.cardl` files in
this repository, with checks confirming that comment and string
contents never receive keyword scopes, that `mithril-ore` is a
single identifier token, and that `my-count-1` splits into a name,
an operator, and a number (8/8 checks pass). A load test inside an
actual VS Code GUI window has not been done yet.

## Other editors

The grammar is a standard TextMate grammar and can be reused by any
editor or highlighter that accepts `.tmLanguage.json` definitions.

## Design notes

The keyword set follows the grammar and the contextual-keyword table in
SPEC §2 (Cardinal has no reserved words; the grammar highlights the
spellings that act as keywords in their usual positions). Comments
(`//`) and strings are matched before keywords, so their contents are
never highlighted as keywords. Identifiers follow the lexical rule of
SPEC §2.1 — a hyphen belongs to the name when followed by a letter or
underscore — so `mithril-ore` tokenizes as one identifier while
`my-count-1` splits into a name, an operator, and a number.
