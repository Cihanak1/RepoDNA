# VS Code Workspace Trust Model (`untrustedWorkspaces.supported = "limited"`)

The RepoDNA VS Code extension declares:

```json
"capabilities": {
  "untrustedWorkspaces": {
    "supported": "limited",
    "restrictedConfigurations": [
      "repodna.pythonPath",
      "repodna.backendUrl",
      "repodna.autoStartBackend"
    ]
  }
}
```

## Behavior Matrix

| Action | Untrusted Workspace | Trusted Workspace |
| :--- | :--- | :--- |
| Auto-start local Python backend | **Blocked** | Allowed (if `autoStartBackend` enabled) |
| Honor workspace `.vscode/settings.json` `pythonPath` | **Ignored** (VS Code restricted configuration) | Allowed |
| Honor workspace `backendUrl` | **Ignored** | Allowed (loopback-only validated) |
| Load workspace `.repodna/plugins/*.yml` | **Read-only inspection blocked until trusted** | Declarative zero-execution evaluation only |
| View extension help & trust status | Allowed | Allowed |
| Execute target repository code / scripts | **Never** (forbidden in all modes) | **Never** (forbidden in all modes) |
