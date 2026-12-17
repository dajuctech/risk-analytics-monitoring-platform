# Notebooks

Exploration only - nothing in the platform depends on notebooks. Run the pipeline first
(`make pipeline`), then:

```bash
uv run --with jupyter jupyter lab notebooks/
```

`01_explore_portfolio.ipynb` loads the reporting tables from `data/processed/risk_analytics.db`
and walks through the P05 deterioration story.
