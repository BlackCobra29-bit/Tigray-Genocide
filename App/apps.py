import mimetypes

from django.apps import AppConfig


class AppConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'App'

    def ready(self):
        from pillow_heif import register_heif_opener

        register_heif_opener()
        # Django serves media directly and some hosts lack a WebP MIME mapping.
        mimetypes.add_type("image/webp", ".webp")

        import App.signals  # noqa: F401
