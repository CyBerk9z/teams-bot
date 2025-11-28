# app/api/v1/teams/router.py
from fastapi import APIRouter, Request, HTTPException, Depends,status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
import httpx
from contextlib import asynccontextmanager

from app.core.logging import get_logger
from app.services.teams.teams_service import TeamsService

logger = get_logger(__name__)

@asynccontextmanager
async def lifespan(app):
    """アプリケーションのライフサイクル管理"""
    app.state.httpx_client = httpx.AsyncClient(timeout=10.0)
    yield
    await app.state.httpx_client.aclose()

router = APIRouter(lifespan=lifespan)
security = HTTPBearer()

async def get_httpx_client(request: Request) -> httpx.AsyncClient:
    """httpxクライアントを取得する依存関係"""
    return request.app.state.httpx_client

# -----------------------------------------------------------
# Bot Frameworkからのイベント受信エンドポイント
# -----------------------------------------------------------
@router.post("/messages")
async def teams_messages(
    request: Request,
    client: httpx.AsyncClient = Depends(get_httpx_client),
):
    """
    Microsoft Bot Frameworkからのすべてのイベントを受信するエンドポイント
    """
    logger.info("Received request from Teams")
    
    # 署名検証
    auth_header = request.headers.get("Authorization")
    if not await TeamsService.verify_signature(request, auth_header):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    activity = await request.json()
    logger.info(f"Activity received: {activity}")

    # アクティビティのタイプに応じて処理を振り分ける
    await TeamsService.handle_activity(activity, client)

    return JSONResponse(content={}, status_code=202)
