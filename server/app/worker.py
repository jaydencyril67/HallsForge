from __future__ import annotations

import os
from pathlib import Path
from typing import Callable


WORKER_IMAGE = os.getenv("HALLSFORGE_WORKER_IMAGE", "hallsforge-worker:0.1.0")


def run_in_docker(
    script: str,
    job_dir: Path,
    host_job_dir: Path,
    on_log: Callable[[str], None],
) -> None:
    """Execute untrusted user code in a disposable, isolated Docker container."""
    try:
        import docker
    except ImportError as exc:
        raise RuntimeError("Docker worker support is not installed on this server.") from exc

    job_dir.mkdir(parents=True, exist_ok=True)
    host_job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "script.py").write_text(script, encoding="utf-8")
    os.chmod(job_dir, 0o777)
    os.chmod(job_dir / "script.py", 0o444)

    client = docker.from_env()
    container = None
    try:
        container = client.containers.run(
            WORKER_IMAGE,
            command=["/work/script.py"],
            detach=True,
            auto_remove=False,
            working_dir="/work",
            user="10001:10001",
            network_disabled=True,
            read_only=True,
            mem_limit="1g",
            nano_cpus=1_000_000_000,
            pids_limit=128,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            tmpfs={"/tmp": "rw,noexec,nosuid,size=67108864"},
            volumes={str(host_job_dir.resolve()): {"bind": "/work", "mode": "rw"}},
            environment={"PYTHONDONTWRITEBYTECODE": "1"},
            stdout=True,
            stderr=True,
        )
        for chunk in container.logs(stream=True, follow=True):
            line = chunk.decode("utf-8", errors="replace").rstrip()
            on_log(line)
        result = container.wait(timeout=10)
        if result.get("StatusCode") != 0:
            raise RuntimeError("Isolated worker failed. Review the generation logs.")
    except docker.errors.ImageNotFound as exc:
        raise RuntimeError(
            f"Worker image {WORKER_IMAGE!r} is missing. Build it using the server setup instructions."
        ) from exc
    except docker.errors.DockerException as exc:
        raise RuntimeError(f"Could not start isolated worker: {exc}") from exc
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except docker.errors.DockerException:
                pass
        client.close()
