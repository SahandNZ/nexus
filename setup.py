"""Expose the flat src tree as the nexus package."""

from setuptools import find_packages, setup

setup(
    package_dir={"nexus": "src"},
    packages=["nexus", *("nexus." + name for name in find_packages("src"))],
)
