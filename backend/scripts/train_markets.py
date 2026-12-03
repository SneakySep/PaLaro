"""Convenience CLI to train the team margin and total models.

Usage (from ``backend/``)::

    .\\.venv\\Scripts\\python.exe -m scripts.train_markets
"""

from data_pipeline.training.market_train import main

if __name__ == "__main__":
    raise SystemExit(main())
