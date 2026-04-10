#!/usr/bin/env python3
import os
import uvicorn

if __name__ == "__main__":
    # Em alguns ambientes (ex.: iCloud Drive / sandbox) o watchfiles pode falhar com
    # "Operation not permitted". Por isso, deixamos reload desativado por padrão.
    reload_enabled = os.getenv("UVICORN_RELOAD", "0").strip() in {"1", "true", "True", "yes", "YES"}
    port = int(os.getenv("PORT", "8000"))

    uvicorn.run(
        "api.app:app",
        host="0.0.0.0",
        port=port,
        reload=reload_enabled
    )





