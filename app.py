"""Run it: flask --app app run   (or: python app.py)"""
from metro import create_app

app = create_app()

if __name__ == '__main__':
    app.run(debug=False, port=5000)
