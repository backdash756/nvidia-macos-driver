#!/usr/bin/env python3
"""gen_air_math.py <AIR text> : writes plugin/nvmtl_air_math.inc from the AIR text of plugin/nvmtl_air_math.metal.

The text is what Apple's compiler makes of the .metal file without fast math, disassembled by the plugin: run a program that
compiles the file plus one kernel calling every function with the plugin's AIR cache pointed at a directory, and pass the .ll
file found there. Only functions, tables and the intrinsics they call are kept; attributes and metadata are not."""
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).resolve().parents[1] / "plugin/nvmtl_air_math.inc"


def short(name):
    m = re.fullmatch(r"_ZL\d+(nmp_\w+?|kTwoOverPi)(f|ff|fRi)?", name)
    return m and "nmp." + m[1].removeprefix("nmp_")


def parts(text):
    names = {n: short(n) for n in re.findall(r"@(_ZL\w+)", text)}
    assert all(names.values()), names
    clean = lambda s: re.sub(r"@(_ZL\w+)", lambda m: "@" + names[m[1]], s)
    functions, declares, tables = {}, {}, {}
    for m in re.finditer(r"^(@_ZL\w+) = internal (.*constant.*)$", text, re.M):
        tables[names[m[1][1:]]] = clean(f"{m[1]} = internal {m[2]}")
    for m in re.finditer(r"^declare (.*?) @([\w.]+)\((.*?)\)(?= |$).*$", text, re.M):
        args = [re.match(r"<[^>]*>|\w+(?: addrspace\(\d\))?", a.strip())[0] for a in m[3].split(", ")]
        if m[2].startswith("llvm.abs"):
            args[1] += " immarg"
        declares[m[2]] = f"declare {m[1]} @{m[2]}({', '.join(args)})"
    for m in re.finditer(r"^define internal fastcc (\w+) @(_ZL\w+)\((.*?)\) unnamed_addr .*?\{\n(.*?)^\}$", text, re.M | re.S):
        args = ", ".join(re.match(r"\w+", a)[0] + " " + a.rsplit(" ", 1)[1] for a in m[3].split(", "))
        body = re.sub(r"(, !\S+ !\d+)+$| #\d+(?=$|,)", "", m[4], flags=re.M)
        body = re.sub(r"(, ![\w.]+ !\d+)+", "", body)
        body = re.sub(r"\b(tail |notail )?call fastcc ", "call ", body).replace("tail call ", "call ")
        body = re.sub(r"ptr noundef nonnull align 4 dereferenceable\(4\) |ptr nonnull |float noundef ", lambda k: k[0].split()[0] + " ", body)
        functions[names[m[2]]] = clean(f"define internal {m[1]} @{m[2]}({args}) {{\n{body}}}")
    return functions, declares, tables


def main():
    functions, declares, tables = parts(pathlib.Path(sys.argv[1]).read_text())
    quote = lambda s: "\n".join('    "' + line.replace("\\", "\\\\").replace('"', '\\"') + '\\n"' for line in s.split("\n"))
    out = ["// Written by tools/gen_air_math.py from nvmtl_air_math.metal. Do not edit.",
           "static const struct nmp_part { const char *name, *text; } nmp_parts[] = {"]
    for kind in (tables, functions, declares):
        for name in sorted(kind):
            out.append(f'  {{ "{name}",\n{quote(kind[name])} }},')
    out.append("};")
    text = "\n".join(out) + "\n"
    assert "!" not in re.sub(r'"[^"]*"', lambda m: m[0] if " !" in m[0] else "", text), "metadata left"
    assert " #" not in text
    OUT.write_text(text)
    print(f"{OUT.name}: {len(functions)} functions, {len(declares)} intrinsics, {len(tables)} table, {len(text)} bytes")


if __name__ == "__main__":
    main()
