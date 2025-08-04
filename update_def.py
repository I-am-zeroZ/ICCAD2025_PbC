def parse_pl_file(pl_file):
    pl_data = {}
    with open(pl_file, 'r') as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            parts = line.strip().split()
            if len(parts) < 4:
                continue
            name = parts[0]
            x = int(float(parts[1]))
            y = int(float(parts[2]))
            orient = parts[4] if parts[3] == ':' else parts[3]
            pl_data[name] = (x, y, orient)
    return pl_data

def update_def_with_pl(def_file, pl_data, output_file):
    updated_lines = []
    inside_components = False

    with open(def_file, 'r') as f:
        for line in f:
            # Identify the COMPONENTS section
            if line.strip().startswith("COMPONENTS"):
                inside_components = True
                updated_lines.append(line)
                continue

            if inside_components:
                if line.strip().startswith("END COMPONENTS"):
                    inside_components = False
                    updated_lines.append(line)
                    continue

                # Match component placement line
                match = line.strip().split()
                print(match)
                if len(match) >= 3 and match[0] == '-':
                    name = match[1]
                    macro = match[2]
                    for i in range(3, len(match)):
                        if match[i] == 'PLACED':
                            i += 1  # Skip 'PLACED'
                            break
                    print(name)
                    if name in pl_data:
                        x, y, orient = pl_data[name]
                        match[i+1] = str(x)
                        match[i+2] = str(y)
                        match[i+4] = orient
                        new_line = " ".join(match) + "\n"
                        updated_lines.append(new_line)
                        continue  # Skip appending old line
            updated_lines.append(line)

    with open(output_file, 'w') as f:
        f.writelines(updated_lines)

    print(f"[INFO] Updated DEF file written to: {output_file}")

# --------- Example Usage ---------
if __name__ == "__main__":
    import sys

    if len(sys.argv) != 4:
        print("Usage: python update_def_from_pl.py original.def updated.pl output.def")
    else:
        def_path = sys.argv[1]
        pl_path = sys.argv[2]
        out_path = sys.argv[3]
    update_def_with_pl(def_path, parse_pl_file(pl_path), out_path)
    print(f"[INFO] Processing {def_path} with {pl_path} to create {out_path}")
