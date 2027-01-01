"""Audit the archived cluster evidence, optionally rerunning Icarus and controls."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from reference import SEED, vectors

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RTL = [ROOT / 'rtl' / ('m12_' + name + '.v')
       for name in ('bf16_mac', 'core', 'quad', 'sram', 'cluster')]
EVIDENCE = HERE / 'results.json'
CONTROLS = {
    'bf16_half_up': ('m12_quad.v', 'rsp_rdata[15] && (rsp_rdata[16] || (|rsp_rdata[14:0]))',
                     'rsp_rdata[15]', 'store mismatch group=1'),
    'fp32_half_up': ('m12_bf16_mac.v', 'norm[2] && (norm[3] || (|norm[1:0]))',
                     'norm[2]', 'store mismatch group=1'),
    'dot2_bias': ('m12_core.v', 'base0 + {{15{dot[16]}},dot}',
                  "base0 + {{15{dot[16]}},dot} + 32'd1", 'store mismatch group=1'),
    'repeat_store': ('m12_quad.v', 'STORE: state[i] <= DONE;',
                     'STORE: state[i] <= STORE;', 'unsolicited/duplicate store group=1'),
    'ignore_memory_error': ('m12_quad.v', 'if (rsp_error) begin',
                            "if (1'b0) begin", 'completion mismatch group=2'),
}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def execute(directory, mode, mutation=None):
    files = []
    for path in RTL:
        if mutation and path.name == mutation[0]:
            src = path.read_text(encoding='ascii')
            check(src.count(mutation[1]) == 1, 'Mutation site missing or ambiguous')
            path = directory / path.name
            path.write_bytes(src.replace(mutation[1], mutation[2]).encode('ascii'))
        files.append(str(path))
    subprocess.run(['iverilog', '-g2012', '-s', 'stress', '-Pstress.XOR_BANK=' + str(mode),
                    '-o', 'bench.vvp', str(HERE / 'stress.sv'), *files],
                   cwd=directory, check=True, timeout=90)
    result = subprocess.run(['vvp', 'bench.vvp'], cwd=directory, timeout=180, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = result.stdout
    if mutation:
        check(result.returncode != 0 and 'FATAL:' in log and mutation[3] in log,
              'Mutation escaped or failed for an unrelated reason\n' + log)
        return mutation[3]
    lines = [line for line in log.splitlines() if line.startswith('PASS ')]
    check(result.returncode == 0 and len(lines) == 1, 'Cluster simulation failed\n' + log)
    return {key: int(value) for key, value in
            (field.split('=') for field in lines[0].split()[1:])}


def validate(report, counts):
    check(report['negative_controls'] == {key: mut[3] for key, mut in CONTROLS.items()},
          'Missing negative controls')
    rows = report['simulations']
    check([row['map'] for row in rows] == [0, 1], 'Both bank maps are required')
    success = counts['bf16_descriptors'] + counts['dot2_descriptors']
    retired = success + sum(counts[k] for k in ('numeric', 'invalid', 'parity', 'write_reply'))
    for row in rows:
        check(row['retired'] == retired and row['cancelled'] == counts['flush_descriptors']
              and row['accepted'] == retired + row['cancelled'], 'Descriptor accounting')
        check(row['parity_errors'] == counts['parity'] and
              row['write_reply_errors'] == counts['write_reply'], 'Fault coverage')
        committed = success + counts['write_reply']
        check(row['stores'] - row['flush_stores'] == committed and
              row['acks'] - row['flush_acks'] == committed, 'Store accounting')
        check(row['flush_stores'] > row['flush_acks'] == row['flush_held'] == 16,
              'Missing reset with outstanding store')
        check(all(row[field] > 0 for field in
                  ('cmd_stalls', 'done_stalls', 'req_stalls', 'full_cycles', 'four_bank_cycles')),
              'Missing backpressure or concurrency coverage')
        check(row['reads'] >= 2 * (counts['dot2_terms'] + counts['bf16_terms']),
              'Too few operand reads')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rtl', action='store_true', help='replay simulations and controls')
    parser.add_argument('--record', action='store_true', help='replace results after a fresh replay')
    args = parser.parse_args()
    check(__debug__, 'Run with assertions enabled')
    check(args.rtl or not args.record, '--record requires --rtl')
    data, counts = vectors()
    files = RTL + [HERE / name for name in ('reference.py', 'stress.sv', 'audit.py')]
    source_hash = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in files}
    inputs = dict(seed=SEED, vectors_sha256=hashlib.sha256(data).hexdigest(),
                  source_sha256=source_hash, counts=counts)
    archived = None if args.record else json.loads(EVIDENCE.read_text(encoding='ascii'))
    if args.rtl:
        with TemporaryDirectory(prefix='m12-cluster-') as scratch:
            tmp = Path(scratch)
            (tmp / 'vectors.txt').write_bytes(data)
            rows = [execute(tmp, mode) for mode in (0, 1)]
            controls = {key: execute(tmp, 0, mutation) for key, mutation in CONTROLS.items()}
        report = dict(inputs=inputs, simulations=rows, negative_controls=controls)
    else:
        report = archived
    validate(report, counts)
    check(report['inputs'] == inputs, 'Source or vector evidence changed')
    if args.record:
        EVIDENCE.write_bytes((json.dumps(report, sort_keys=True, indent=2) + '\n').encode('ascii'))
    else:
        check(report == archived, 'Fresh simulation differs from archived counters')
    label = 'RTL replay' if args.rtl else 'archived evidence'
    print(f"PASS cluster {label}: two maps, {report['simulations'][0]['retired']} retirements/map, "
          f"{len(CONTROLS)} negative controls")


if __name__ == '__main__':
    main()
