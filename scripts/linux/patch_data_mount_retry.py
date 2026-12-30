#!/usr/bin/env python3
"""Inject a bounded ENOENT retry + diagnostic panic for offline scratch Data mount.

Runs on the fully patched XNU work tree (.cache/xnu-work/bsd/kern/kern_exec.c) after
all kernel patches have been applied. Idempotent via marker UKE_DATA_MOUNT_RETRY_V1.

Background: offline scratch Data mount can race APFS/IOMedia volume publication and
fail once with ENOENT(2) ("offline scratch Data mount failed: 2", seen intermittently
in split builds). Retrying every 500 ms for up to 15 s covers the race; if it still
fails, the panic string reports native_owner_data_stage and RamBlock/persist state so
the exact failing sub-step is visible on the panic screen.
"""
import sys
from pathlib import Path

MARKER = 'UKE_DATA_MOUNT_RETRY_V1'
TARGET = 'if (data_error) panic("offline scratch Data mount failed: %d", data_error);'

REPLACEMENT = r'''if (data_error) { /* UKE_DATA_MOUNT_RETRY_V1 */
		extern void delay(int usec);
		extern volatile uint32_t native_ram_block_ready __attribute__((weak_import));
		extern volatile uint32_t native_data_persist_state __attribute__((weak_import));
		for (int uke_dm_try = 1; uke_dm_try <= 30 && data_error == ENOENT; uke_dm_try++) {
			printf("UKE65 Data mount ENOENT try %d/30: stage=%d persist_state=%d ram_ready=%u\n",
			    uke_dm_try, (int)native_owner_data_stage,
			    &native_data_persist_state ? (int)native_data_persist_state : -1,
			    &native_ram_block_ready ? (unsigned)native_ram_block_ready : 0u);
			delay(500000);
			data_error = native_owner_data_prepare(p, (user_addr_t)scratch_addr);
		}
	}
	if (data_error) panic("offline scratch Data mount failed: %d [stage=%d persist=%d ram=%u]",
	    data_error, (int)native_owner_data_stage,
	    &native_data_persist_state ? (int)native_data_persist_state : -1,
	    &native_ram_block_ready ? (unsigned)native_ram_block_ready : 0u);'''


def main():
    if len(sys.argv) != 2:
        raise SystemExit('usage: patch_data_mount_retry.py <kern_exec.c>')
    p = Path(sys.argv[1])
    txt = p.read_text(encoding='utf-8')
    if MARKER in txt:
        print('patch_data_mount_retry: already applied')
        return
    count = txt.count(TARGET)
    if count != 1:
        raise SystemExit(f'patch_data_mount_retry: expected exactly 1 target line, found {count}')
    p.write_text(txt.replace(TARGET, REPLACEMENT, 1), encoding='utf-8')
    print(f'patch_data_mount_retry: applied to {p}')


if __name__ == '__main__':
    main()
