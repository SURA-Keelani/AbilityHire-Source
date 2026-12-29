from website import create_app

app = create_app()

if __name__ == "__main__":
    if app.config["ABILITYHIRE_ENV"] != "local":
        raise SystemExit("Use serve.py behind the trusted HTTPS proxy, not the development server.")
    app.run(host="127.0.0.1", port=5000, debug=False)
