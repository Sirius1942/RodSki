"""rodski 自带的 perception backend（v11.13.0）：目前只有 ``gui_agent``（经 rodski-gui-agent SDK 看图定位）。

经 ``[project.entry-points."rodski.perception_backends"]`` 注册；只在显式指定
``perception_backend=gui_agent`` 时使用（不参与自动选择，见 ``vision.registry.EXPLICIT_ONLY_BACKENDS``）。
"""
