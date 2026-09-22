# Real-Time Chat Application

A real-time messaging application built with FastAPI, PostgreSQL, Redis, and WebSockets.
It supports user authentication, one-to-one conversations, unread message counts, and a
responsive web chat client.

## Features

- User registration and JWT authentication
- One-to-one conversations
- Real-time messaging with WebSockets
- Message delivery and read statuses: `send`, `delivered`, and `seen`
- Conversation previews showing the latest message
- Unread message count for every conversation
- User search for starting new conversations
- Automatic WebSocket reconnection
- Redis Pub/Sub support for multiple API instances
- Docker Compose setup for the API, PostgreSQL, and Redis

## Architecture

Messages are first stored in PostgreSQL with a `send` status. The API then publishes the
message to a Redis channel associated with the recipient. Connected clients receive the
message through their WebSocket connection.

Redis Pub/Sub also solves the multi-server connection problem: users do not need to be
connected to the same API server. If two users are connected to different API instances,
Redis forwards the message to the instance serving the recipient.

## Requirements

- Docker Desktop with Docker Compose

Python dependencies are installed inside the API container, so a local Python installation
is not required to run the application with Docker.

## Getting Started

Start the application with:

```bash
docker compose up --build
```

Open the web client at:

```text
http://localhost:8000/
```

The client is also available directly at `http://localhost:8000/client/`.

To test real-time messaging, open the client in two browser tabs, register two different
users, and start a conversation between them.

The interactive API documentation is available at:

```text
http://localhost:8000/docs
```

Stop the containers with:

```bash
docker compose down
```

PostgreSQL data is stored in the `pgdata` Docker volume and remains available after the
containers are stopped.

## API Endpoints

| Method | Route | Description |
|---|---|---|
| `POST` | `/auth/register` | Register a user with `{username, password}` |
| `POST` | `/auth/login` | Log in and receive an access token |
| `GET` | `/users` | List users; requires a Bearer token |
| `POST` | `/conversations` | Get or create a conversation with `{user_id}` |
| `GET` | `/conversations` | List conversations with latest message and unread count |
| `GET` | `/conversations/{id_conv}/messages` | Get conversation history |
| `WS` | `/ws?token=<JWT>` | Connect to the real-time messaging channel |

## WebSocket Messages

Send a message:

```json
{"type":"message","conv_id":1,"content":"Hello"}
```

Mark a conversation as read:

```json
{"type":"seen","conv_id":1}
```

The server can send message, acknowledgement, status, and error events. The complete
WebSocket protocol is documented in the module docstring in `app/routers/ws.py`.

## Data Model

- `users`: user accounts and password hashes
- `conversations`: one-to-one conversation participants
- `messages`: message content, timestamps, sender, conversation, and delivery status

## Project Structure

```text
app/
├── main.py                 # FastAPI application and routes
├── database.py             # SQLAlchemy database setup
├── models.py               # Database models
├── schemas.py              # Pydantic schemas
├── security.py             # Password hashing and JWT handling
├── redis_client.py         # Redis connection
├── routers/                # Authentication, users, conversations, and WebSockets
└── static/index.html       # Web chat client
```

## Production Notes

Before deploying to production:

- Set a strong `SECRET_KEY` environment variable.
- Replace `create_all()` with a migration tool such as Alembic.
- Remove the development `--reload` option.
- Configure secure HTTPS and WebSocket connections.
- Add pagination for large message histories.
- Add rate limiting and stronger operational monitoring.
