# app/services/teams/teams_service.py
import jwt
from app.core.config import settings
from fastapi import Request
from typing import Dict, Any, List
from app.core.logging import get_logger
from app.services.rag.rag_service import RagService
from app.db.master_prisma.prisma import Prisma
from app.services.teams.teams_install_service import TeamsInstallService
from app.core.exceptions import AppException, ErrorCode
import re
import time
from datetime import datetime, timedelta
import httpx
from typing import Dict, Any


logger = get_logger(__name__)

# 手動キャッシュの定義
_OPENID_CONFIG_CACHE: Dict[str, Any] = {}
_OPENID_CONFIG_CACHE_EXPIRY: datetime = datetime.min

_SIGNING_KEYS_CACHE: Dict[str, Any] = {} # jwks_uriをキーとする
_SIGNING_KEYS_CACHE_EXPIRY: Dict[str, datetime] = {}

_BOT_TOKEN_CACHE: str = ""
_BOT_TOKEN_CACHE_EXPIRY: datetime = datetime.min

CACHE_TTL_SECONDS = 86400 # 1日

OPENID_CONFIG_URL = "https://login.botframework.com/v1/.well-known/openidconfiguration"

async def get_openid_config() -> Dict[str, Any]:
    """
    Bot FrameworkのOpenID Connectメタデータを取得・キャッシュする
    """
    global _OPENID_CONFIG_CACHE, _OPENID_CONFIG_CACHE_EXPIRY

    if _OPENID_CONFIG_CACHE and datetime.now() < _OPENID_CONFIG_CACHE_EXPIRY:
        return _OPENID_CONFIG_CACHE

    async with httpx.AsyncClient() as client:
        response = await client.get(OPENID_CONFIG_URL)
        response.raise_for_status()
        _OPENID_CONFIG_CACHE = response.json()
        _OPENID_CONFIG_CACHE_EXPIRY = datetime.now() + timedelta(seconds=CACHE_TTL_SECONDS)
        return _OPENID_CONFIG_CACHE

async def get_signing_keys(jwks_uri: str) -> List[Dict[str, Any]]:
    """
    JWKSエンドポイントから署名キーを取得・キャッシュする
    """
    global _SIGNING_KEYS_CACHE, _SIGNING_KEYS_CACHE_EXPIRY

    if jwks_uri in _SIGNING_KEYS_CACHE and datetime.now() < _SIGNING_KEYS_CACHE_EXPIRY[jwks_uri]:
        return _SIGNING_KEYS_CACHE[jwks_uri]

    async with httpx.AsyncClient() as client:
        response = await client.get(jwks_uri)
        response.raise_for_status()
        _SIGNING_KEYS_CACHE[jwks_uri] = response.json()["keys"]
        _SIGNING_KEYS_CACHE_EXPIRY[jwks_uri] = datetime.now() + timedelta(seconds=CACHE_TTL_SECONDS)
        return _SIGNING_KEYS_CACHE[jwks_uri]

class TeamsService:

    @staticmethod
    async def verify_signature(request: Request, auth_header: str) -> bool:
        """
        Bot Frameworkからのリクエストの署名を検証する
        """
        if not auth_header:
            logger.warning("Missing Authorization header.")
            return False

        try:
            scheme, token = auth_header.split(" ", 1)
            if scheme.lower() != "bearer" or not token:
                logger.warning(f"Invalid Authorization header format: {scheme}")
                return False
        except ValueError:
            logger.warning("Malformed Authorization header.")
            return False

        try:
            # 1. OpenIDメタデータを取得
            openid_config = await get_openid_config()
            issuer = openid_config["issuer"]
            
            # 2. 署名キーを取得
            jwks_uri = openid_config["jwks_uri"]
            signing_keys = await get_signing_keys(jwks_uri)

            # 3. トークンヘッダーからキーID (kid) を取得
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if not kid:
                logger.error("Token header does not contain 'kid'.")
                return False

            # 4. kidに一致する署名キーを検索
            signing_key = next((key for key in signing_keys if key["kid"] == kid), None)
            if not signing_key:
                logger.error(f"Signing key not found for kid: {kid}")
                # TODO: キャッシュをクリアして再試行するロジックを追加する可能性
                return False

            # 5. 公開鍵を構築
            public_key = jwt.algorithms.RSAAlgorithm.from_jwk(signing_key)

            # 6. トークンをデコードして検証
            jwt.decode(
                token,
                key=public_key,
                algorithms=["RS256"],
                issuer=issuer,
                audience=settings.TEAMS_BOT_APP_ID,
                leeway=5 * 60,  # 5分のクロックスキューを許容
            )
            
            logger.info("JWT signature verified successfully.")
            return True

        except jwt.ExpiredSignatureError:
            logger.warning("JWT validation failed: Token has expired.")
            return False
        except jwt.InvalidTokenError as e:
            logger.error(f"JWT validation failed: {e}", exc_info=True)
            return False
        except Exception as e:
            logger.error(f"An unexpected error occurred during JWT validation: {e}", exc_info=True)
            return False

    @staticmethod
    async def send_welcome_message(activity: Dict[str, Any], client: httpx.AsyncClient):
        """
        インストールしたユーザーとの1:1の会話を開始し、ウェルカムメッセージを送信する
        """
        bot_token = await TeamsService._get_bot_access_token()
        headers = {"Authorization": f"Bearer {bot_token}"}
        
        service_url = activity.get("serviceUrl")
        installer_id = activity.get("from", {}).get("id")
        bot_id = activity.get("recipient", {}).get("id")
        tenant_id = activity.get("conversation", {}).get("tenantId")

        # 1:1の会話を作成
        create_conversation_url = f"{service_url}v3/conversations"
        conversation_params = {
            "bot": {"id": bot_id},
            "isGroup": False,
            "members": [{"id": installer_id}],
            "tenantId": tenant_id,
        }

        try:
            conv_response = await client.post(create_conversation_url, json=conversation_params, headers=headers)
            conv_response.raise_for_status()
            conversation_id = conv_response.json()["id"]

            # アダプティブカードを送信
            card_payload = {
                "type": "message",
                "conversation": {"id": conversation_id},
                "attachments": [
                    {
                        "contentType": "application/vnd.microsoft.card.adaptive",
                        "content": {
                            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                            "type": "AdaptiveCard",
                            "version": "1.5",
                            "body": [
                                {
                                    "type": "TextBlock",
                                    "text": "Inthub Botのインストールありがとうございます！",
                                    "weight": "bolder",
                                    "size": "medium"
                                },
                                {
                                    "type": "TextBlock",
                                    "text": "ご利用を開始するには、まず御社のCompany IDを登録してください。Company IDは管理者から提供されます。",
                                    "wrap": True
                                },
                                {
                                    "type": "Input.Text",
                                    "id": "companyId",
                                    "placeholder": "Company IDを入力",
                                    "label": "Company ID"
                                }
                            ],
                            "actions": [
                                {
                                    "type": "Action.Submit",
                                    "title": "登録",
                                    "data": {
                                        "action": "registerCompany"
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

            post_message_url = f"{service_url}v3/conversations/{conversation_id}/activities"
            await client.post(post_message_url, json=card_payload, headers=headers)
            logger.info(f"Sent welcome message to user {installer_id}")

        except Exception as e:
            logger.error(f"Failed to send welcome message: {e}", exc_info=True)

    @staticmethod
    async def handle_activity(activity: Dict[str, Any], client: httpx.AsyncClient) -> None:
        """
        受信したアクティビティを処理する
        """
        activity_type = activity.get("type")
        logger.info(f"Handling activity of type: {activity_type}")

        if activity_type == "message":
            # Action.Submitは、activity.valueに値を入れてmessageタイプとして送信される
            if activity.get("value"):
                # valueにactionのdataをマージする
                value = activity.get("value", {})
                action_data = value.pop("action", None)
                if action_data == "registerCompany":
                    await TeamsService.handle_company_registration(activity, client)
            else:
                # 通常のメッセージ処理
                is_group_chat = activity.get("conversation", {}).get("conversationType") in ["channel", "groupChat"]
                is_mentioned = any(
                    mention.get("mentioned", {}).get("id") == activity.get("recipient", {}).get("id")
                    for mention in activity.get("entities", [])
                )
                if not is_group_chat or is_mentioned:
                    await TeamsService.handle_message(activity, client)

        elif activity_type == "installationUpdate":
            await TeamsInstallService.handle_installation_update(activity, client)
        
        else:
            logger.warning(f"Unhandled activity type: {activity_type}")

    @staticmethod
    async def handle_company_registration(activity: Dict[str, Any], client: httpx.AsyncClient):
        """アダプティブカードからの会社登録アクションを処理する"""
        value = activity.get("value", {})
        company_id = value.get("companyId")
        teams_tenant_id = activity.get("conversation", {}).get("tenantId")
        logger.info(f"Attempting to register company_id '{company_id}' for tenant '{teams_tenant_id}'")

        try:
            await TeamsInstallService.complete_installation(teams_tenant_id, company_id)
            success_message = "ありがとうございます。会社の登録が完了しました。これから社内ナレッジに関する質問にお答えします。"
            await TeamsService.send_reply(activity, success_message, client)
        except AppException as e:
            logger.error(f"Failed to register company: {e.message}", exc_info=True)
            await TeamsService.send_reply(activity, f"登録に失敗しました: {e.message}", client)
        except Exception as e:
            logger.error(f"Unexpected error during company registration: {e}", exc_info=True)
            await TeamsService.send_reply(activity, "予期せぬエラーが発生しました。", client)


    @staticmethod
    async def handle_message(activity: Dict[str, Any], client: httpx.AsyncClient) -> None:
        """
        'message'タイプのアクティビティを処理する
        """
        # メンション部分をテキストから除去
        text = activity.get("text", "")
        question = re.sub(r'<at>.*?</at>', '', text).strip()

        if not question:
            logger.info("Message without question text after removing mentions.")
            # 内容がない場合は応答しない
            return

        logger.info(f"Received question: {question}")

        try:
            # company_idを取得
            teams_tenant_id = activity.get("conversation", {}).get("tenantId")
            company_id = await TeamsService.get_company_id_by_teams_tenant_id(teams_tenant_id)

            # RAGサービスを呼び出し
            answer = await RagService.query_index(query=question, company_id=company_id, top_k=3)
            
            # 応答を送信
            await TeamsService.send_reply(activity, answer['answer'], client)

        except AppException as e:
            logger.error(f"Error handling message: {e.message}", exc_info=True)
            error_message = f"エラーが発生しました: {e.message}"
            await TeamsService.send_reply(activity, error_message, client)
        except Exception as e:
            logger.error(f"Unexpected error in handle_message: {e}", exc_info=True)
            error_message = "申し訳ありません、予期せぬエラーが発生しました。"
            await TeamsService.send_reply(activity, error_message, client)
    
    @staticmethod
    async def get_company_id_by_teams_tenant_id(teams_tenant_id: str) -> str:
        """TeamsのテナントIDからcompany_idを取得する"""
        if not teams_tenant_id:
            raise AppException(ErrorCode.BAD_REQUEST, "Teams tenant ID is required.")

        async with Prisma() as db:
            workspace = await db.teamsworkspace.find_unique(
                where={"teamsTenantId": teams_tenant_id},
                include={"tenant": True}
            )
            if not workspace or not workspace.tenant:
                raise AppException(ErrorCode.NOT_FOUND, f"Workspace for tenant '{teams_tenant_id}' not found or not associated with a company.")
            
            return workspace.tenant.companyId

    @staticmethod
    async def handle_installation_update(activity: Dict[str, Any], client: httpx.AsyncClient) -> None:
        """
        'installationUpdate'タイプのアクティビティを処理する
        Botがチームに追加または削除されたときにトリガーされる
        """
        # 実装をTeamsInstallServiceに委譲
        await TeamsInstallService.handle_installation_update(activity)


    @staticmethod
    async def _get_bot_access_token() -> str:
        """
        Bot Frameworkのアクセストークンを取得・キャッシュする
        """
        global _BOT_TOKEN_CACHE, _BOT_TOKEN_CACHE_EXPIRY

        if _BOT_TOKEN_CACHE and datetime.now() < _BOT_TOKEN_CACHE_EXPIRY:
            return _BOT_TOKEN_CACHE

        async with httpx.AsyncClient() as client:
            token_url = f"https://login.microsoftonline.com/{settings.AZURE_TENANT_ID}/oauth2/v2.0/token"
            response = await client.post(
                token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": settings.TEAMS_BOT_APP_ID,
                    "client_secret": settings.TEAMS_BOT_APP_SECRET,
                    "scope": "https://api.botframework.com/.default",
                },
            )
            response.raise_for_status()
            data = response.json()
            
            _BOT_TOKEN_CACHE = data["access_token"]
            # トークンの有効期限の95%でキャッシュを失効させる
            expiry_seconds = data.get("expires_in", 3600) * 0.95
            _BOT_TOKEN_CACHE_EXPIRY = datetime.now() + timedelta(seconds=expiry_seconds)
            
            return _BOT_TOKEN_CACHE

    @staticmethod
    async def send_reply(activity: Dict[str, Any], text: str, client: httpx.AsyncClient) -> None:
        """
        ユーザーに応答メッセージを送信する
        """
        bot_token = await TeamsService._get_bot_access_token()
        headers = {"Authorization": f"Bearer {bot_token}"}

        reply_activity = {
            "type": "message",
            "from": activity.get("recipient"),
            "recipient": activity.get("from"),
            "conversation": activity.get("conversation"),
            "replyToId": activity.get("id"),
            "text": text,
        }

        service_url = activity.get("serviceUrl")
        conversation_id = activity.get("conversation", {}).get("id")
        
        post_url = f"{service_url}v3/conversations/{conversation_id}/activities"
        
        try:
            response = await client.post(post_url, json=reply_activity, headers=headers)
            response.raise_for_status()
            logger.info(f"Sent reply successfully to conversation {conversation_id}")
        except httpx.HTTPStatusError as e:
            logger.error("Failed to send reply: {} - {}", e.response.status_code, e.response.text, exc_info=True)
            # TODO: トークン失効の場合の再試行ロジック
            raise AppException(ErrorCode.SERVICE_UNAVAILABLE, "Failed to send message to Teams.")


