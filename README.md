
## Realtime Chatbot

The Realtime Chatbot provides real-time domain monitoring and updates via Telegram. The main focus of recent changes is improving **code readability** and **maintainability**. This project is a replication of the original realtime chatbot from [here](https://github.com/kay0005-kzg/telegram-bq-bot).



## Original Design

* All commands, helpers, logic, and initialization were in a single `main.py`.
* Code was lengthy and hard to manage.
* Fixed variables were scattered in the file, making updates prone to errors and data inconsistencies.


## New Structure

* `main.py` is split into separate folders for **commands** and **helpers**.
* Fixed variables are now stored in **config files**, so updates can be done in one place without modifying multiple files.



## File Structure
```
├── bot/
│   ├── main.py              # Main bot initialisation
│   ├── config.py            # Configuration management
│   ├── bq_client.py         # BigQuery client wrapper
│   ├── commands.py          # Bot commands
│   ├── table_renderer.py    # Data visualization & table formatting
│   └── helpers.py           # Utility functions
├── sql/
│   ├── apf_function.sql     # Acquisition Performance query
│   ├── dpf_function.sql     # Deposit Performance query
│   ├── dist_function.sql    # Distribution query
│   └── pmh_*.sql            # Payment Health queries
├── logs/                    # Runtime logs and user data
│   ├── registered_users.json
│   ├── invite_tokens.json
│   ├── group_policies.json
│   └── events-YYYYMMDD.jsonl
└── .env                     # Environment variables
```


## Deployment

### Prerequisites
- Python 3.11 or 3.12, python 3.13 and above does not work
- Google Cloud credentials with BigQuery access
- Telegram Bot Token
- Required Python packages (see requirements)

### Environment Setup
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="your_token"
export BQ_PROJECT="your_project"
```

### Production Considerations
- Use proper logging configuration
- Set up monitoring and alerting
- Configure appropriate BigQuery quotas
- Implement backup strategies for user data
- Use environment-specific configurations