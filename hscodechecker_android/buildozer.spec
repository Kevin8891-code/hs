[app]

title = 三人刑HS编码税率查询器
package.name = hscodechecker
package.domain = org.sanrenxing
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,db,sqlite3
version = 4.1.0
requirements = python3,kivy,sqlite3,jieba
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.skip_update = False
android.accept_sdk_license = True
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = True
p4a.branch = develop

# SDL2 国内镜像配置
sdl2.url = https://mirrors.ustc.edu.cn/sdl/release/SDL2-2.30.3.tar.gz
sdl2_image.url = https://mirrors.ustc.edu.cn/sdl_image/release/SDL2_image-2.8.0.tar.gz
sdl2_mixer.url = https://mirrors.ustc.edu.cn/sdl_mixer/release/SDL2_mixer-2.6.3.tar.gz
sdl2_ttf.url = https://mirrors.ustc.edu.cn/sdl_ttf/release/SDL2_ttf-2.20.2.tar.gz

[buildozer]
log_level = 2
warn_on_root = 1

# 国内PyPI镜像
pypi.url = https://pypi.tuna.tsinghua.edu.cn/simple
pypi.extra_index_url = https://mirrors.aliyun.com/pypi/simple/
