How To - build and serve these pages
======================================================================

This tree is RST under ``api/docs`` (not ``campus_market_api/docs`` — the
generated page said otherwise, which was simply wrong). Sphinx is installed as
a locked dev dependency, so no extra setup is needed.

Build once::

    cd api
    uv run sphinx-build -b html docs docs/_build

Serve with live reload while editing::

    cd api
    uv run sphinx-autobuild docs docs/_build

Editing ``api/docs/*.rst`` is picked up automatically by the second command.
Neither command is part of CI, and nothing publishes the result — see
``index.rst`` for what this tree is and is not.

**The backend's real manual is** ``api/README.md``. If you are looking for how
to start the server, run the tests, set configuration or diagnose a failure,
that file is the one you want; this page is only about building these pages.
