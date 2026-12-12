"""Fetch Overture features inside a bbox using HTTP range reads (no full download)."""
import io, json, re, sys, concurrent.futures as cf
import requests, pyarrow.parquet as pq, pyarrow as pa

BASE = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com"
REL = "release/2026-11-18.0"
S = requests.Session()

class RangeFile(io.RawIOBase):
    def __init__(self, url):
        self.url, self.pos = url, 0
        h = S.head(url); h.raise_for_status(); self.size = int(h.headers["Content-Length"])
        self.cache = {}
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else (self.pos + off if whence == 1 else self.size + off); return self.pos
    def read(self, n=-1):
        if n < 0: n = self.size - self.pos
        if n == 0 or self.pos >= self.size: return b""
        end = min(self.size, self.pos + n) - 1
        r = S.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}); r.raise_for_status()
        self.pos = end + 1; return r.content
    def readinto(self, b):
        d = self.read(len(b)); b[:len(d)] = d; return len(d)

def keys(theme):
    out, token = [], None
    while True:
        u = f"{BASE}/?list-type=2&prefix={REL}/{theme}/" + (f"&continuation-token={requests.utils.quote(token)}" if token else "")
        t = S.get(u).text
        out += re.findall(r"<Key>([^<]+)</Key>", t)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", t)
        if not m: return out
        token = m.group(1)

def rg_bbox(md, rg):
    cols = {md.row_group(rg).column(i).path_in_schema: md.row_group(rg).column(i) for i in range(md.num_columns)}
    try:
        st = {k: cols[f"bbox.{k}"].statistics for k in ("xmin", "xmax", "ymin", "ymax")}
        return st["xmin"].min, st["xmax"].max, st["ymin"].min, st["ymax"].max
    except KeyError:
        return None

def fetch(theme, bbox, columns):
    x0, y0, x1, y1 = bbox
    def one(key):
        f = pq.ParquetFile(RangeFile(f"{BASE}/{key}"))
        md, tables = f.metadata, []
        for rg in range(md.num_row_groups):
            b = rg_bbox(md, rg)
            if b and (b[1] < x0 or b[0] > x1 or b[3] < y0 or b[2] > y1):
                continue
            t = f.read_row_group(rg, columns=columns)
            bb = t.column("bbox").to_pylist()
            keep = [i for i, v in enumerate(bb) if not (v["xmax"] < x0 or v["xmin"] > x1 or v["ymax"] < y0 or v["ymin"] > y1)]
            if keep: tables.append(t.take(keep))
        return tables
    res = []
    with cf.ThreadPoolExecutor(16) as ex:
        for ts in ex.map(one, keys(theme)):
            res += ts
    return pa.concat_tables(res).to_pylist() if res else []

if __name__ == "__main__":
    theme, out = sys.argv[1], sys.argv[2]
    cols = sys.argv[3].split(",")
    bbox = (79.893, 6.845, 79.913, 6.861)
    rows = fetch(theme, bbox, cols)
    import shapely  # noqa
    from shapely import wkb
    for r in rows:
        if "geometry" in r and r["geometry"] is not None:
            r["geometry"] = wkb.loads(r["geometry"]).__geo_interface__
    json.dump(rows, open(out, "w"), default=str)
    print(theme, len(rows))
