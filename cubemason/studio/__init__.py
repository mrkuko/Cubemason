"""Cubemason Studio: the local web app (Build panel, AI chat, preview, save into the project)."""
from .agent import install
from .app import main

__all__ = ["install", "main"]
