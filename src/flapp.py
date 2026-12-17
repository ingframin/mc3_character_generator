"""Run the character generator web UI in your browser.

    .venv\\Scripts\\python src/flapp.py

then open http://127.0.0.1:5000 . For the same UI in an application window
(no browser chrome), use src/desktop_app.py instead.
"""
from webapp.app import app

if __name__ == "__main__":
    app.run(debug=True)
