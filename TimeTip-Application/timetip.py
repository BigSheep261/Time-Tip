"""TimeTip source entry point and backwards-compatible public imports."""
from app.time_tip.bootstrap import main
from app.time_tip.data.store import Store
from app.time_tip.presentation.window import TimeTipWindow, make_app_icon
from app.time_tip.version import APP_VERSION, DISPLAY_VERSION
from app.time_tip.presentation.theme import (APP_NAME, STYLESHEET, Theme, available_themes,
                                    build_stylesheet, register_theme)

if __name__ == "__main__":
    main()
