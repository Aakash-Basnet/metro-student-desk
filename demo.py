"""The demo: a made-up semester in its own database (instance/demo.db), apart from your real data.

    flask --app demo seed --reset          # fill it (the AI plans it when Ollama runs)
    flask --app demo run --port 5056       # http://127.0.0.1:5056
"""
from metro import create_app

app = create_app(demo=True)

if __name__ == '__main__':
    app.run(debug=False, port=5056)
