import os

from apiflask import APIFlask
from flask_cors import CORS
from api.users.routes import bp as users_bp
from api.requests.routes import bp as requests_bp

app = APIFlask(
    __name__,
    title="Docuchain API",
    version="1.0.0",
)

CORS(
    app,
    supports_credentials=True,
    origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        # "https://your-frontend.vercel.app",
    ]
)

app.register_blueprint(users_bp)
app.register_blueprint(requests_bp)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)

# Test commit
# Test commit 2
# Test commit 3
# Test commit 4