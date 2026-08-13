from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import INTERNAL_USER_ID, User
from app.repositories.base import Repository

INTERNAL_USER_NAME = "Usuário interno"


class UserRepository(Repository):
    def __init__(self, session: Session, timezone: str = "America/Sao_Paulo") -> None:
        super().__init__(session)
        self._timezone = timezone

    def get_or_create_internal_user(self) -> User:
        user = self._session.get(User, INTERNAL_USER_ID)
        if user is not None:
            return user

        user = User(
            id=INTERNAL_USER_ID,
            name=INTERNAL_USER_NAME,
            timezone=self._timezone,
        )
        self._session.add(user)
        self._session.flush()
        return user
