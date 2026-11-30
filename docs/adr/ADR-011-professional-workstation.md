# ADR-011: Professional Workstation Architecture & Bundled Production UI

- **Status:** Accepted
- **Date:** 2026-11-30
- **Release:** `v0.14.0 — Professional Workstation`

## Context
Through v0.13.0, RepoDNA accumulated 11 top-level feature tabs, scattered export buttons, unversioned local preferences, and a Python wheel that did not bundle the built React Workstation UI.

## Decision
1. Adopt **Concept A (IDE-Inspired Docked Workstation)** with a shared CSS token system (Light, Dark, System, High-Contrast), a compact Activity Rail + Status Bar, Unified Findings Investigation, Unified Report Center, and versioned safe `localStorage` preferences (`schema_version: 2`) with reset-layout recovery.
2. Bundle compiled production frontend assets into `backend/repodna/webui/` (package data in `pyproject.toml`) and mount them in `backend/repodna/api/app.py` with SPA fallback so `repodna start` from a clean wheel install serves the full Workstation UI.
3. Close carryover verification debt with a real VS Code Extension Host test suite and a real related open-source multi-repository benchmark (`pallets/markupsafe` + `pallets/jinja` + `pallets/flask`).
