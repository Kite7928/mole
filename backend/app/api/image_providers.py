"""
图片生成服务提供商配置API
"""
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..services.image_provider_manager import image_provider_manager
from ..services.runtime_credentials import runtime_credential_service
from ..core.config import settings

router = APIRouter(tags=["图片生成配置"])

_SECRET_KEY_MARKERS = ("key", "secret", "token", "password", "credential")
_IMAGE_PROVIDER_SETTING_NAMES = {
    "tongyi_wanxiang": ("COGVIEW_API_KEY", "TONGYI_WANXIANG_API_KEY"),
    "pexels": ("PEXELS_API_KEY",),
    "leonardo": ("LEONARDO_API_KEY",),
    "stable_diffusion": ("STABLE_DIFFUSION_API_KEY",),
}
_DEPLOYMENT_IMAGE_PROVIDER_KEYS = {
    setting_name: getattr(settings, setting_name, None)
    for setting_names in _IMAGE_PROVIDER_SETTING_NAMES.values()
    for setting_name in setting_names
}


def _contains_secret_shaped_key(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            any(marker in str(key).lower() for marker in _SECRET_KEY_MARKERS)
            or _contains_secret_shaped_key(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_secret_shaped_key(item) for item in value)
    return False


def _validate_public_api_config(value: dict) -> dict:
    if _contains_secret_shaped_key(value):
        raise ValueError("请通过 api_key 字段提交图片提供商密钥")
    return value


def _apply_runtime_api_key(provider_type: str, api_key: str | None) -> None:
    for setting_name in _IMAGE_PROVIDER_SETTING_NAMES.get(provider_type, ()):
        value = api_key if api_key else _DEPLOYMENT_IMAGE_PROVIDER_KEYS.get(setting_name)
        setattr(settings, setting_name, value)


class ProviderConfigCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    """创建提供商配置请求"""
    provider_type: str = Field(..., description="提供商类型")
    name: str = Field(..., min_length=1, max_length=100, description="配置名称")
    api_config: dict = Field(default={}, description="非敏感 API 元数据")
    default_params: dict = Field(default={}, description="默认生成参数")
    api_key: Optional[str] = Field(default=None, max_length=2000, description="运行时 API Key，将加密保存")
    is_default: bool = Field(default=False, description="是否设为默认")
    priority: int = Field(default=0, description="优先级")

    @field_validator("api_config")
    @classmethod
    def reject_secret_api_config(cls, value: dict) -> dict:
        return _validate_public_api_config(value)


class ProviderConfigUpdate(BaseModel):
    """更新提供商配置请求"""
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    api_config: Optional[dict] = None
    default_params: Optional[dict] = None
    api_key: Optional[str] = Field(default=None, max_length=2000, description="运行时 API Key，将加密保存")
    is_enabled: Optional[bool] = None
    is_default: Optional[bool] = None
    priority: Optional[int] = None

    @field_validator("api_config")
    @classmethod
    def reject_secret_api_config(cls, value: Optional[dict]) -> Optional[dict]:
        return _validate_public_api_config(value) if value is not None else value


class CoverGenerateRequest(BaseModel):
    """生成封面图请求"""
    title: str = Field(..., min_length=1, description="文章标题")
    provider_id: Optional[int] = Field(None, description="指定提供商配置ID")
    width: int = Field(default=900, ge=100, le=1920, description="图片宽度")
    height: int = Field(default=500, ge=100, le=1080, description="图片高度")
    style: str = Field(default="professional", description="图片风格")


@router.get("/types", response_model=dict)
async def get_provider_types():
    """
    获取所有可用的图片生成提供商类型
    """
    try:
        providers = image_provider_manager.get_available_provider_types()
        return {
            "success": True,
            "providers": providers
        }
    except Exception as e:
        logger.error("获取提供商类型失败")
        raise HTTPException(status_code=500, detail="获取提供商类型失败")


@router.get("/configs", response_model=dict)
async def get_all_configs(db: AsyncSession = Depends(get_db)):
    """
    获取所有图片生成提供商配置
    """
    try:
        configs = await image_provider_manager.get_all_configs(db)
        return {
            "success": True,
            "configs": configs
        }
    except Exception as e:
        logger.error("获取配置列表失败")
        raise HTTPException(status_code=500, detail="获取配置列表失败")


@router.get("/configs/{config_id}", response_model=dict)
async def get_config(config_id: int, db: AsyncSession = Depends(get_db)):
    """
    获取单个配置详情
    """
    try:
        config = await image_provider_manager.get_config(db, config_id)
        if not config:
            raise HTTPException(status_code=404, detail="配置不存在")
        
        return {
            "success": True,
            "config": config
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("获取配置失败")
        raise HTTPException(status_code=500, detail="获取配置失败")


@router.post("/configs", response_model=dict)
async def create_config(
    request: ProviderConfigCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    创建新的图片生成提供商配置
    
    示例:
    ```json
    {
        "provider_type": "pollinations",
        "name": "Pollinations免费生成",
        "api_config": {},
        "default_params": {"width": 900, "height": 500},
        "is_default": true,
        "priority": 0
    }
    ```
    """
    try:
        config = await image_provider_manager.create_config(
            db=db,
            provider_type=request.provider_type,
            name=request.name,
            api_config=request.api_config,
            default_params=request.default_params,
            is_default=request.is_default,
            priority=request.priority
        )
        api_key = (request.api_key or "").strip()
        if api_key:
            await runtime_credential_service.save(
                db,
                f"image_provider:{request.provider_type}",
                {"api_key": api_key},
            )
            _apply_runtime_api_key(request.provider_type, api_key)
            await image_provider_manager.invalidate_provider_cache(request.provider_type)
        
        return {
            "success": True,
            "message": "配置创建成功",
            "config_id": config.id
        }
        
    except Exception as e:
        logger.error("创建配置失败")
        raise HTTPException(status_code=500, detail="创建配置失败")


@router.put("/configs/{config_id}", response_model=dict)
async def update_config(
    config_id: int,
    request: ProviderConfigUpdate,
    db: AsyncSession = Depends(get_db)
):
    """
    更新图片生成提供商配置
    """
    try:
        values = request.model_dump(exclude_unset=True)
        api_key = values.pop("api_key", None)
        config = await image_provider_manager.update_config(
            db=db,
            config_id=config_id,
            **values
        )
        
        if not config:
            raise HTTPException(status_code=404, detail="配置不存在")

        if api_key is not None:
            normalized_key = api_key.strip()
            if normalized_key:
                await runtime_credential_service.save(
                    db,
                    f"image_provider:{config.provider_type}",
                    {"api_key": normalized_key},
                )
                _apply_runtime_api_key(config.provider_type, normalized_key)
                if config.provider_type in {"pexels", "tongyi_wanxiang"} and not config.is_enabled:
                    config.is_enabled = True
                    await db.commit()
            else:
                await runtime_credential_service.delete(db, f"image_provider:{config.provider_type}")
                _apply_runtime_api_key(config.provider_type, None)
            await image_provider_manager.invalidate_provider_cache(config.provider_type)
        
        return {
            "success": True,
            "message": "配置更新成功"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("更新配置失败")
        raise HTTPException(status_code=500, detail="更新配置失败")


@router.delete("/configs/{config_id}", response_model=dict)
async def delete_config(config_id: int, db: AsyncSession = Depends(get_db)):
    """
    删除图片生成提供商配置
    """
    try:
        config = await image_provider_manager.get_config(db, config_id)
        if not config:
            raise HTTPException(status_code=404, detail="配置不存在")
        success = await image_provider_manager.delete_config(db, config_id)
        if not success:
            raise HTTPException(status_code=404, detail="配置不存在")
        provider_type = config["provider_type"]
        await runtime_credential_service.delete(db, f"image_provider:{provider_type}")
        _apply_runtime_api_key(provider_type, None)
        await image_provider_manager.invalidate_provider_cache(provider_type)
        
        return {
            "success": True,
            "message": "配置删除成功"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("删除配置失败")
        raise HTTPException(status_code=500, detail="删除配置失败")


@router.post("/configs/{config_id}/test", response_model=dict)
async def test_config(config_id: int, db: AsyncSession = Depends(get_db)):
    """
    测试配置是否有效
    
    会尝试使用配置生成一张测试图片来验证配置是否正确
    """
    try:
        result = await image_provider_manager.test_config(db, config_id)
        return result
        
    except Exception as e:
        logger.error("测试配置失败")
        raise HTTPException(status_code=500, detail="测试配置失败")


@router.post("/generate-cover", response_model=dict)
async def generate_cover(
    request: CoverGenerateRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    生成文章封面图
    
    示例:
    ```json
    {
        "title": "人工智能如何改变世界",
        "provider_id": 1,
        "width": 900,
        "height": 500,
        "style": "tech"
    }
    ```
    """
    try:
        image_path = await image_provider_manager.generate_cover(
            db=db,
            title=request.title,
            provider_id=request.provider_id,
            width=request.width,
            height=request.height,
            style=request.style
        )
        
        if not image_path:
            raise HTTPException(status_code=500, detail="图片生成失败")
        
        # 返回图片URL（相对于uploads目录）
        from pathlib import Path
        from ..core.config import settings
        
        upload_path = Path(image_path)
        relative_path = upload_path.name
        
        return {
            "success": True,
            "message": "封面图生成成功",
            "cover_image_url": f"uploads/{relative_path}",
            "title": request.title
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("生成封面图失败")
        raise HTTPException(status_code=500, detail="生成封面图失败")


@router.post("/quick-setup", response_model=dict)
async def quick_setup(db: AsyncSession = Depends(get_db)):
    """
    快速设置 - 创建推荐的默认配置
    
    会自动创建/收敛为以下图源（按优先级排序）：
    1. Pollinations.ai（主图源，无需 API Key）
    2. Pexels（次级图库，需 API Key）
    3. 通义万相（DashScope 文生图，配 API Key 后启用）
    """
    try:
        created_configs = await image_provider_manager.initialize_default_configs(db)
        strategy = await image_provider_manager.apply_pollinations_pexels_strategy(db)
        return {
            "success": True,
            "message": f"快速设置完成，创建了 {len(created_configs)} 个配置",
            "configs": created_configs,
            "strategy": strategy,
            "note": "当前策略：Pollinations 主图源，Pexels 次级，通义万相第三"
        }
        
    except Exception as e:
        logger.error("快速设置失败")
        raise HTTPException(status_code=500, detail="快速设置失败")


class TongyiConfigRequest(BaseModel):
    """通义万相配置请求。密钥可走设置页加密保存，或部署环境变量。"""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="通义万相（阿里）", description="配置名称")
    api_key: Optional[str] = Field(default=None, max_length=2000, description="DashScope API Key")
    model: str = Field(default="wanx2.1-t2i-turbo", description="文生图模型")
    is_default: bool = Field(default=False, description="是否设为默认")


@router.post("/setup-tongyi", response_model=dict)
async def setup_tongyi(
    request: TongyiConfigRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    快速配置通义万相（阿里 DashScope 文生图）

    固定调用 ``POST https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis``，
    再轮询 ``GET /api/v1/tasks/{task_id}``。密钥可在此提交，或由
    ``TONGYI_WANXIANG_API_KEY`` / ``COGVIEW_API_KEY`` 提供。
    """
    try:
        from ..core.config import settings
        from ..services.image_providers import TONGYI_ALLOWED_MODELS, TONGYI_DEFAULT_MODEL, TONGYI_SYNTHESIS_URL

        api_key = (request.api_key or "").strip()
        if api_key:
            await runtime_credential_service.save(db, "image_provider:tongyi_wanxiang", {"api_key": api_key})
            _apply_runtime_api_key("tongyi_wanxiang", api_key)
        is_configured = bool(api_key or settings.COGVIEW_API_KEY or settings.TONGYI_WANXIANG_API_KEY)
        model = request.model.strip() if request.model in TONGYI_ALLOWED_MODELS else TONGYI_DEFAULT_MODEL
        config = await image_provider_manager.create_config(
            db=db,
            provider_type="tongyi_wanxiang",
            name=request.name,
            api_config={
                "base_url": TONGYI_SYNTHESIS_URL,
                "model": model,
            },
            default_params={
                "width": 900,
                "height": 500,
                "style": "professional"
            },
            is_default=request.is_default and is_configured,
            is_enabled=is_configured,
            priority=2
        )
        await image_provider_manager.invalidate_provider_cache("tongyi_wanxiang")
        
        return {
            "success": True,
            "message": "通义万相配置成功",
            "config_id": config.id,
            "provider_type": "tongyi_wanxiang",
            "endpoint": TONGYI_SYNTHESIS_URL,
            "model": model,
            "note": "固定调用 DashScope 异步文生图；配 Key 后进入 Pollinations > Pexels > 通义 候选链"
        }
        
    except Exception as e:
        logger.error("配置通义万相失败")
        raise HTTPException(status_code=500, detail="配置通义万相失败")
