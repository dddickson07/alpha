# Alpha — Quick Start Guide

**⚠️ DISCLAIMER:** Alpha is a research aid only. Not financial advice.

## 5-Minute Setup

### 1. Prerequisites
```bash
# macOS (with Homebrew)
brew install python@3.11 postgresql

# Linux (Ubuntu/Debian)
sudo apt-get install python3.11 postgresql

# Start PostgreSQL
brew services start postgresql  # macOS
sudo systemctl start postgresql  # Linux
```

### 2. Clone & Install
```bash
cd /path/to/Alpha
pip install -e .
```

### 3. Configure Database
```bash
# Create PostgreSQL database (one-time)
createdb alpha_db
createuser -P alpha  # Set password to 'alpha' (or any password)

# Update .env
cp .env.example .env
# Edit .env and set:
# DATABASE_URL=postgresql://alpha:password@localhost:5432/alpha_db
```

### 4. Initialize
```bash
alpha init  # Creates tables
```

### 5. Backfill Your First Ticker
```bash
alpha backfill --ticker AAPL --days 30
alpha list-signals --ticker AAPL --limit 5
```

### 6. Start the API
```bash
alpha serve
# Visit http://localhost:8000/docs for interactive API
```

---

## Quick Commands

```bash
# Backfill a ticker
alpha backfill --ticker TSLA --days 7

# List all signals
alpha list-signals

# View statistics
alpha stats

# Start API server
alpha serve

# See all commands
alpha --help
```

---

## Troubleshooting

### PostgreSQL Connection Error
```bash
# Check PostgreSQL is running
psql -U alpha -d alpha_db -c "SELECT 1"

# If fails, restart PostgreSQL
brew services restart postgresql  # macOS
sudo systemctl restart postgresql  # Linux
```

### "No such module 'alpha'"
```bash
pip install -e .
```

### Database Already Exists
```bash
dropdb alpha_db
createdb alpha_db
alpha init
```

---

## Next Steps

- Read `README.md` for full documentation
- Review `ASSUMPTIONS.md` for design decisions
- Check `AUDIT.md` for Phase 0 findings
- Run tests: `pytest tests/ -v`
- Add a new data source: see "Adding a New Data Source" in README.md

---

**For help:** Run `alpha --help` or check the README.
