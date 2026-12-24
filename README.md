# Soliskit

Soliskit's portfolio: Pinto, Tetris, and every project Soliskit makes next.

**[Pinto](https://github.com/Soliskit-Studio/pinto).** Video calls run in the browser, with nothing to install.

**[Tetris](https://github.com/Soliskit-Studio/tetris-js).** The classic game, rebuilt for the browser. [Play it at soliskit.com/tetris](https://soliskit.com/tetris/).

## Run the checks

Install the Node.js version pinned in `package.json`. From the repository root, install the pinned npm and the locked dependencies, then run the checks CI runs:

```sh
npm install --global "npm@$(node -p 'require("./package.json").engines.npm')"
npm ci
npm run lint
npm run format:check
npm run typecheck
npm test
python3 -m unittest discover -s .github/tests -p 'test_*.py'
```

CI also runs `ruff check .` and `ruff format --check .` with Ruff 0.17.8.

To preview the page, serve the repository root, for example with `python3 -m http.server`, and open http://localhost:8000. Tetris appears at `/tetris` only on the published site.

## Publish

After the Test workflow passes on `main`, `.github/workflows/pages.yml` qualifies the current Tetris `main`, builds the site with Jekyll, adds Tetris at `/tetris`, and publishes to GitHub Pages. Pull requests run the checks but publish nothing.
