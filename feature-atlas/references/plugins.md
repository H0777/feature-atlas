# Language plugins

Run `feature-atlas doctor` to inspect the installed backends and suffixes. For the bundled example, from the repository root, set ATLAS to the trusted launcher.

```sh
"$ATLAS" trace --root "$PWD/examples/booking" --feature confirm-booking --scope src --analyzer auto
"$ATLAS" impact --root "$PWD/examples/booking" --file src/notices.py --scope src --analyzer python
```

On a mixed checkout use `--analyzer typescript --analyzer javascript` to link both sides of imports. Named selection leaves other supported files on the structural backend. Omitting the option preserves the previous Graphify workflow. With `auto`, Dart uses its helper if installed and falls back to the regex extractor with a warning otherwise. Explicit `--analyzer dart` requires the helper. The legacy `--dart-analyzer` remains available separately. Supply `--dart-package` only with a known local Dart package name.

Use identical options for indexing, evidence, impact, trace and baseline comparison. JSON includes active engines in `graph.analyzers`. Changing a selection, plugin implementation, pinned runtime or Dart helper changes the plugin cache key. Unchanged scopes can reuse the graph. Changes rebuild and relink the selected plugin sources. Eligible Graphify files can reuse individual parses.

## Coverage

All syntax adapters use pinned Tree-sitter grammars and work on the selected source bytes. They extract declarations and infer relationships from names, imports, types, construction and inheritance. The Dart helper resolves elements with the Dart analyzer. Inspect the confidence and warnings even after cache hits. An inferred call is a review candidate. It cannot establish runtime behavior.

| Plugin | Examples of links | Important limits |
| --- | --- | --- |
| python | Relative and absolute imports, aliases, bases, typed parameters, instance fields | No environment imports, decorators or dynamic dispatch resolution |
| javascript | Relative ES modules, CommonJS bindings, arrows, classes, JSX files | No bundler aliases or arbitrary re-exports |
| typescript | JavaScript interop, typed variables, interfaces, TSX | No tsconfig paths, conditional types or full generic inference |
| java | Packages, named imports, constructors, interfaces, methods by argument count | Same-arity overloads may be omitted |
| kotlin | Package imports, aliases, delegation, parameters, properties | No compiler plugins or extension dispatch |
| swift | Classes, protocols, inheritance and receivers within the selected scope | Select one module at a time. Project target membership is unknown |
| go | Package functions, import aliases, method receivers and embedded structs | No build tags or module graph. Use unambiguous package paths |
| rust | Structs, impls, traits, crate imports and aliases | No macro expansion, Cargo metadata or full trait selection |
| dart | Selected Dart files, SDK and explicit local package mapping | Requires the optional helper. External packages can remain unresolved |

Only JavaScript and TypeScript share a module namespace across languages. The linker does not run builds, read external dependency trees or execute code in the project. It can miss dynamic dispatch and infer an incorrect link when sources are incomplete. Inspect the indicated declarations before changing code.

## Add an adapter

1. Work in the trusted tool repository. Register a unique lowercase key in `lib/analyzers.py` with a tuple of extensions and a grammar name. The registry supplies the CLI choices and extension routing. Check that each suffix is an approved source type in `lib/atlas_cache.py`. Add a pinned grammar to `graph_backend._PINS` and hash-locked wheels on all four target platforms.
2. Add `lib/plugin_KEY.py` exporting a stateless `Adapter(Syntax)`. See `plugin_python.py` for a complete example. Set node names for types, functions, calls, constructors, members and variable bindings from the grammar. Use the default grammar factory or override `grammar(module, suffix)`. Never import native grammars at module load. Adapter code is trusted and imported before the worker enters its sandbox.
3. Return names from hooks. `imports` yields (module, symbol, local alias), `resolve` returns paths from the selected index, `bases` yields (relation, name), and `binding` returns (variable, type). `owner` connects out-of-line methods. `call` returns (receiver, name, constructor flag). Use an empty receiver for a direct call and a question mark for an unknown expression. Avoid copying raw source and diagnostics. List anonymous callback or signature node types in `local_scopes` to isolate parameters without inventing a graph node. For package imports, the optional `submodule(module, symbol, matches)` hook may resolve a unique child module when the symbol is absent. Return an empty string on ambiguity. Register shared helper files in `sources` so their changes invalidate caches.
4. Keep project-supplied plugin paths, configuration and executable discovery disabled. The common linker controls IDs, warnings, containment, ambiguity and size bounds. The native Dart adapter uses the same graph contract through a dedicated worker.
5. Add cross-file fixtures with a duplicate method name in `lib/test_analyzers.py`, plus negative cases for missing imports, syntax errors and unknown receivers. Run the suites described in the engine README. Include new trusted modules in the release, then verify the installed versions and test the example above.
