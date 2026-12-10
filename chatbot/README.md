# Nutrition Chatbot

This Chainlit app answers food and calorie questions using the repository's
`data/calories.csv` dataset. It calculates calories and kJ from the dataset's
per-100-gram values and the weights provided in a question. It does not use
Chroma, external search services, or make up values for foods missing from the
dataset.

## Run locally

1. Install the app dependencies:

   ```powershell
   python -m pip install -r chatbot/requirements.txt
   ```

2. Set `OPENAI_API_KEY`, `CHAINLIT_AUTH_SECRET`, `CHAINLIT_USERNAME`, and
   `CHAINLIT_PASSWORD` in your local environment. Do not put real credentials
   in tracked files.
3. From the repository root, start the app:

   ```powershell
   Set-Location chatbot
   chainlit run agentic_chatbot.py --host 127.0.0.1 --port 8000
   ```

## Deploy on Render

1. Push this repository to GitHub and create a Render Web Service using the
   repository's `render.yaml` Blueprint.
2. When prompted, provide `OPENAI_API_KEY`, `CHAINLIT_USERNAME`, and
   `CHAINLIT_PASSWORD`. Render generates `CHAINLIT_AUTH_SECRET`.
3. Deploy. The Render service uses the provided calorie CSV at
   `data/calories.csv`; no Chroma database or Exa API key is required.

The free Render plan may spin down after inactivity. The calorie dataset is
read-only and is loaded from the repository at startup.
