from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROTO_DIR = ROOT / "proto"
PROTO_FILE = PROTO_DIR / "scenegraph.proto"


def grpc_tools_include() -> Path | None:
    try:
        import grpc_tools  # type: ignore[import-not-found]
    except ImportError:
        return None

    return Path(grpc_tools.__file__).resolve().parent / "_proto"


def build_command(out_dir: Path, language: str, proto_file: Path = PROTO_FILE) -> list[str]:
    include_args = ["-I", str(PROTO_DIR)]
    grpc_include = grpc_tools_include()
    if grpc_include is not None:
        include_args.extend(["-I", str(grpc_include)])

    # Python bindings are generated through grpc_tools.protoc so the gencode
    # version always matches the `protobuf` runtime that grpcio-tools pins.
    # Using a system protoc (e.g. brew's) can produce gencode newer than the
    # installed runtime and trigger ValidateProtobufRuntimeVersion at import.
    # C++ and C# generators are not bundled with grpcio-tools, so they fall
    # back to system protoc.
    if language == "python":
        if grpc_include is None:
            raise RuntimeError(
                "Python generation requires grpcio-tools. Install it with "
                "`python -m pip install grpcio-tools`."
            )
        compiler = [sys.executable, "-m", "grpc_tools.protoc"]
    else:
        protoc = shutil.which("protoc")
        if protoc is None:
            raise RuntimeError(
                f"{language} generation requires the protoc compiler. "
                "grpcio-tools does not ship a C++ or C# generator. Install "
                "protoc, or run with `--language python`."
            )
        compiler = [protoc]

    language_out = out_dir / language
    language_out.mkdir(parents=True, exist_ok=True)

    if language == "python":
        out_args = [f"--python_out={language_out}"]
    elif language == "cpp":
        out_args = [f"--cpp_out={language_out}"]
    elif language == "csharp":
        out_args = [
            f"--csharp_out={language_out}",
            "--csharp_opt=file_extension=.g.cs",
        ]
    else:
        raise ValueError(f"Unsupported language: {language}")

    return compiler + include_args + out_args + [str(proto_file)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate SceneGraph protobuf bindings.")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "generated",
        help="Output directory for generated source files.",
    )
    parser.add_argument(
        "--language",
        action="append",
        choices=["python", "cpp", "csharp"],
        dest="languages",
        help="Language to generate. Can be passed multiple times. Defaults to all.",
    )
    parser.add_argument("--schema", choices=["scenegraph", "hexg"], default="scenegraph",
                        help="Schema in proto/ to compile (default: scenegraph).")
    args = parser.parse_args()

    languages = args.languages or ["python", "cpp", "csharp"]
    out_dir = args.out.resolve()
    for language in languages:
        command = build_command(out_dir, language, PROTO_DIR / f"{args.schema}.proto")
        print("Running:", " ".join(command))
        subprocess.run(command, cwd=ROOT, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
