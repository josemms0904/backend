"""Module containing API routers for document-related endpoints."""

import json
from collections.abc import Sequence
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, Form, Query, Response, UploadFile, status
from pydantic import BaseModel, ValidationError

from ....shared.api.dependencies.security import CurrentUserDep
from ...catalog.application.services import ServiceCatalogService
from ...users.domain.value_objs import UserRole
from ..application.services import DocumentCommandService, DocumentQueryService
from ..domain.exceptions import DocumentNotFoundError, DocumentValidationError, InvalidDocumentFileError
from .dependencies import get_document_command_service, get_document_query_service, get_service_catalog_service
from .schemas import (
    CreateDocumentDraftRequest,
    DocumentCatalogServiceResponse,
    DocumentFileUrlResponse,
    DocumentResponse,
    FileRequest,
    UpdateDocumentRequest,
)

router = APIRouter()

_T = TypeVar("_T", bound=BaseModel)


def _parse_document_form(raw: str, schema: type[_T]) -> _T:
    """Parsea y valida el campo 'document' enviado como Form JSON."""
    try:
        return schema(**json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as e:
        raise DocumentValidationError(f"Datos del documento invalidos: {e}") from e


def _build_file_request(file: UploadFile, content: bytes) -> FileRequest:
    """Construye un FileRequest validando que el archivo tenga nombre y tipo."""
    if file.filename is None or file.content_type is None:
        raise InvalidDocumentFileError()
    return FileRequest(content=content, filename=file.filename, content_type=file.content_type)


@router.get(path="/services", response_model=Sequence[DocumentCatalogServiceResponse], include_in_schema=False)
async def list_document_services_compat(
    service: Annotated[ServiceCatalogService, Depends(get_service_catalog_service)],
    current_user: CurrentUserDep,
    include_inactive: bool = Query(default=False),
) -> Sequence[DocumentCatalogServiceResponse]:
    """Backward-compatible alias for legacy /documents/services consumers."""
    services = await service.list_services(
        organization_id=current_user.organization_id,
        include_inactive=include_inactive and current_user.role == UserRole.ADMIN,
    )
    return [DocumentCatalogServiceResponse(id=item.id, name=item.name) for item in services if item.id is not None]


@router.post(path="/", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def create_document(
    file: UploadFile,
    service: Annotated[DocumentCommandService, Depends(get_document_command_service)],
    current_user: CurrentUserDep,
    document: str = Form("{}"),
) -> DocumentResponse:
    """Endpoint to create a new document."""
    doc_obj = _parse_document_form(document, CreateDocumentDraftRequest)
    file_content: bytes = await file.read()
    file_data = _build_file_request(file, file_content)

    return await service.create_document(
        data=doc_obj,
        file_data=file_data,
        organization_id=current_user.organization_id,
        user_role=current_user.role,
    )


@router.get(path="/", response_model=Sequence[DocumentResponse])
async def list_documents(
    service: Annotated[DocumentQueryService, Depends(get_document_query_service)],
    current_user: CurrentUserDep,
) -> Sequence[DocumentResponse]:
    """Endpoint to list documents with optional filters."""
    return await service.get_documents(
        organization_id=current_user.organization_id,
        user_role=current_user.role,
    )


@router.get(path="/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: int,
    service: Annotated[DocumentQueryService, Depends(get_document_query_service)],
    current_user: CurrentUserDep,
) -> DocumentResponse:
    """Endpoint to retrieve a document by its ID."""
    doc: DocumentResponse | None = await service.get_document(
        id=document_id,
        organization_id=current_user.organization_id,
        user_role=current_user.role,
    )
    if not doc:
        raise DocumentNotFoundError(document_id=document_id)
    return doc


@router.get(path="/{document_id}/file-url", response_model=DocumentFileUrlResponse)
async def get_document_file_url(
    document_id: int,
    service: Annotated[DocumentCommandService, Depends(get_document_command_service)],
    current_user: CurrentUserDep,
) -> DocumentFileUrlResponse:
    """Endpoint to generate a signed URL for a stored document file."""
    url = await service.get_document_signed_url(
        id=document_id,
        organization_id=current_user.organization_id,
        user_role=current_user.role,
    )
    return DocumentFileUrlResponse(url=url)


@router.patch(path="/{document_id}", response_model=DocumentResponse)
async def update_document(
    document_id: int,
    service: Annotated[DocumentCommandService, Depends(get_document_command_service)],
    current_user: CurrentUserDep,
    document: str = Form(...),
    file: UploadFile | None = None,
) -> DocumentResponse:
    """Endpoint to update an existing document."""
    doc_obj = _parse_document_form(document, UpdateDocumentRequest)

    file_data = None
    if file:
        file_content: bytes = await file.read()
        file_data = _build_file_request(file, file_content)

    return await service.update_document(
        id=document_id,
        data=doc_obj,
        organization_id=current_user.organization_id,
        user_role=current_user.role,
        file_data=file_data,
    )


@router.delete(path="/{document_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_document(
    document_id: int,
    service: Annotated[DocumentCommandService, Depends(get_document_command_service)],
    current_user: CurrentUserDep,
) -> None:
    """Endpoint to delete a document by its ID."""
    await service.delete_document(
        id=document_id,
        organization_id=current_user.organization_id,
        user_role=current_user.role,
    )
