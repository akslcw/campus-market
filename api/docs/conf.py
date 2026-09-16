# ERA001 and PTH100 are off for this file, and only this file. It is the Sphinx
# template's own configuration, kept as generated.
#
# ERA001 fires on the commented-out ``templates_path`` / ``html_static_path``
# examples below (lines 47, 64). They are Sphinx's documented options, and the
# file's job is to carry them as the template wrote them.
#
# PTH100 fires on the two ``os.path.abspath("..")`` calls (lines 20, 24) in the
# template's ``sys.path`` bootstrap. ``Path("..").resolve()`` would satisfy the
# rule, but it is not the same expression: the template's form resolves against
# the working directory, and rewriting it changes how the docs build finds the
# project for a documentation site this project does not publish (see
# ``docs/index.rst``). Not worth changing behaviour to satisfy a path-style
# rule, so the rule is off here instead.
# ruff: noqa: ERA001, PTH100
# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup --------------------------------------------------------------

# If extensions (or modules to document with autodoc) are in another directory,
# add these directories to sys.path here. If the directory is relative to the
# documentation root, use os.path.abspath to make it absolute, like shown here.

import os
import sys

import django

if os.getenv("READTHEDOCS", default="False") == "True":
    sys.path.insert(0, os.path.abspath(".."))
    os.environ["DJANGO_READ_DOT_ENV_FILE"] = "True"
    os.environ["USE_DOCKER"] = "no"
else:
    sys.path.insert(0, os.path.abspath(".."))
os.environ["DATABASE_URL"] = "sqlite:///readthedocs.db"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
django.setup()

# -- Project information -----------------------------------------------------

project = "Campus Market API"
copyright = """2026, Campus Market"""  # noqa: A001
# A001: ``copyright`` is the name Sphinx reads for the page footer - it is a
# configuration key, not a variable of our choosing, so the builtin it shadows
# is not ours to rename.
author = "Campus Market"


# -- General configuration ---------------------------------------------------

# Add any Sphinx extension module names here, as strings. They can be
# extensions coming with Sphinx (named 'sphinx.ext.*') or your custom
# ones.
extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
]

# Add any paths that contain templates here, relative to this directory.
# templates_path = ["_templates"]

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = "alabaster"

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
# html_static_path = ["_static"]
