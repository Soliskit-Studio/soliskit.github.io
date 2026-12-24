# Soliskit

Soliskit's portfolio: Pinto, Tetris, and every project Soliskit makes next.

**[Pinto](https://github.com/Soliskit-Studio/pinto).** Video calls run in the browser, with nothing to install.

**[Tetris](https://github.com/Soliskit-Studio/tetris-js).** The classic game, rebuilt for the browser. [Play it at soliskit.com/tetris](https://soliskit.com/tetris/).

## Run the checks

Install the Node.js version pinned in `package.json`. From the repository root, install the pinned npm and the locked dependencies, then run the local Node.js checks from the Test workflow:

```sh
npm install --global "npm@$(node -p 'require("./package.json").engines.npm')"
npm ci
npm run lint
npm run format:check
npm run typecheck
npm test
```

The Test workflow also runs `ruff check .` and `ruff format --check .` with Ruff 0.17.8. The separate Pages workflow runs the receiver tests. To run them locally:

```sh
python3 -m unittest discover -s .github/tests -p 'test_*.py'
```

To preview the page, serve the repository root, for example with `python3 -m http.server`, and open http://localhost:8000. The source preview has no `/tetris` page. The Pages build adds the qualified game at that path before publishing.

## Publish

After the Test workflow passes for a push to the site's `main` branch, `.github/workflows/pages.yml` qualifies the current Tetris `main`. If qualification succeeds, the workflow builds the site with Jekyll, adds Tetris at `/tetris`, and publishes to GitHub Pages. Pull requests run checks without publishing.
