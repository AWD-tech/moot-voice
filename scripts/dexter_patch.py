"""Apply the low-memory MLX loader and pin the checkpoint in the local installation."""
from pathlib import Path
import sys

root = Path(sys.argv[1]) / "src/server"
backbone = root / "dexter_mlx/backbone.py"
source = backbone.read_text()
start = source.index("    loaded = {}", source.index("def load_backbone_weights("))
end = source.index("    expected =", start)
source = source[:start] + """    # Modified by Moot. Convert one tensor at a time on CPU to limit Metal allocation.
    from safetensors import safe_open
    mx.set_cache_limit(64 * 1024 * 1024)
    loaded = {}
    with safe_open(str(weights_file), framework="pt", device="cpu") as weights, mx.stream(mx.cpu):
        for key in weights.keys():
            name = map_checkpoint_key(key)
            if name is not None:
                tensor = weights.get_tensor(key)
                loaded[name] = convert_tensor(name, mx.array(tensor.numpy()), dtype)
                mx.eval(loaded[name])
                del tensor
    mx.clear_cache()
""" + source[end:]
backbone.write_text(source)

runner = root / "dexter_server/runner.py"
source = runner.read_text()
call = "snapshot_download(repo_id=MODEL_REPO)"
if source.count(call) != 1:
    raise SystemExit("Unexpected Dexter download code.")
runner.write_text("# Modified by Moot to pin the Dexter-1 checkpoint.\n" + source.replace(
    call, f"snapshot_download(repo_id=MODEL_REPO, revision={sys.argv[2]!r})"))
