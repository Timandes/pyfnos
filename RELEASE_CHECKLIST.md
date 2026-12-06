# Fnos 0.14.0 发布准备清单

发布准备日期：2026-12-06。分支：`release/v0.14`。
当前仅准备本地产物；尚未创建发布标签、上传 PyPI/TestPyPI 或创建 GitHub Release。

## 1. 项目结构
- [x] 项目名称已更改为 "fnos"
- [x] 包结构已正确配置 (fnos/ 包含 __init__.py 和 client.py)
- [x] pyproject.toml 配置正确
- [x] README.md 文档完整
- [x] LICENSE 文件已添加
- [x] `pyproject.toml`、`fnos/__init__.py` 和 `uv.lock` 的项目版本统一为 `0.14.0`
- [x] CHANGELOG.md 已整理 `0.14.0` 发布记录并保留 Unreleased 入口

## 2. 构建文件
- [x] fnos-0.14.0.tar.gz (源码分发包)
- [x] fnos-0.14.0-py3-none-any.whl (wheel包)

## 3. 发布前检查
- [x] 完整测试通过：397 项（包含 mock-server 集成测试）
- [x] `uv lock --check --offline` 通过，除项目版本外锁文件保持不变
- [x] `uv build` 成功生成 sdist 和 wheel
- [x] `twine check --strict` 通过
- [x] 两种分发包的元数据、许可证和全部 25 个 `fnos/` 模块已逐文件核对，版本与依赖声明一致
- [x] wheel 在独立虚拟环境中安装后可导入，版本为 `0.14.0`，23 个公开导出均可访问

测试使用的 fnos-mock-server 提交为 `aa9f3c2359b258239e1ff2db3f313475a47bc580`，与 CI 固定版本一致。

以上检查完成后停止，以下发布步骤待用户确认后执行。

## 4. 发布步骤

### 4.1. 测试安装 (可选)
```bash
pip install dist/fnos-0.14.0-py3-none-any.whl
```

### 4.2. 发布到PyPI
```bash
# 安装twine (如果尚未安装)
pip install twine

# 上传到PyPI (需要PyPI账户)
twine upload dist/*
```

### 4.3. 发布到TestPyPI (推荐先测试)
```bash
# 上传到TestPyPI
twine upload --repository testpypi dist/*

# 从TestPyPI安装测试
pip install --index-url https://test.pypi.org/simple/ fnos
```

## 5. 后续版本发布
1. 更新 `fnos/__init__.py` 中的版本号
2. 更新 `pyproject.toml` 中的版本号
3. 更新 `CHANGELOG.md`，运行 `uv lock` 同步 `uv.lock`
4. 运行完整测试和 `uv build`，验证生成的 sdist 与 wheel
5. 经用户确认后上传到 PyPI: `twine upload dist/*`
