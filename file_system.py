#!/usr/bin/env python3
"""file_system - Ext2-style filesystem with inodes, directory entries, and block allocation.

Usage: python file_system.py [--demo]
"""
import sys, time, math

class Inode:
    _counter = 0
    def __init__(self, mode='f', size=0):
        Inode._counter += 1
        self.ino = Inode._counter
        self.mode = mode  # 'f'=file, 'd'=dir, 'l'=symlink
        self.size = size
        self.blocks = []  # direct block indices
        self.indirect = None  # indirect block
        self.nlinks = 1
        self.uid = 0; self.gid = 0
        self.perms = 0o755 if mode == 'd' else 0o644
        self.ctime = self.mtime = self.atime = time.time()

class Block:
    def __init__(self, size=4096):
        self.data = bytearray(size)

class FileSystem:
    BLOCK_SIZE = 4096
    TOTAL_BLOCKS = 1024
    TOTAL_INODES = 256

    def __init__(self):
        self.blocks = [None] * self.TOTAL_BLOCKS
        self.inodes = {}
        self.free_blocks = set(range(self.TOTAL_BLOCKS))
        self.root = self._make_dir()
        self.dirs = {self.root.ino: {'.': self.root.ino, '..': self.root.ino}}

    def _alloc_block(self):
        if not self.free_blocks: raise OSError("No free blocks")
        bid = min(self.free_blocks)
        self.free_blocks.remove(bid)
        self.blocks[bid] = Block(self.BLOCK_SIZE)
        return bid

    def _free_block(self, bid):
        self.blocks[bid] = None
        self.free_blocks.add(bid)

    def _make_dir(self):
        inode = Inode(mode='d')
        self.inodes[inode.ino] = inode
        return inode

    def _resolve(self, path, cwd_ino=None):
        """Resolve path to (parent_ino, name, inode_or_None)."""
        if cwd_ino is None: cwd_ino = self.root.ino
        parts = [p for p in path.split('/') if p]
        if not parts: return cwd_ino, '', self.inodes[self.root.ino]
        current = self.root.ino if path.startswith('/') else cwd_ino
        for i, part in enumerate(parts[:-1]):
            entries = self.dirs.get(current, {})
            if part not in entries: return current, part, None
            current = entries[part]
            if self.inodes[current].mode != 'd': return current, part, None
        name = parts[-1]
        entries = self.dirs.get(current, {})
        if name in entries:
            return current, name, self.inodes[entries[name]]
        return current, name, None

    def create(self, path, content=b''):
        parent_ino, name, existing = self._resolve(path)
        if existing: raise FileExistsError(path)
        inode = Inode(mode='f', size=len(content))
        self.inodes[inode.ino] = inode
        # Allocate blocks
        for i in range(0, len(content), self.BLOCK_SIZE):
            bid = self._alloc_block()
            chunk = content[i:i+self.BLOCK_SIZE]
            self.blocks[bid].data[:len(chunk)] = chunk
            inode.blocks.append(bid)
        self.dirs[parent_ino][name] = inode.ino
        return inode

    def read(self, path):
        _, _, inode = self._resolve(path)
        if inode is None: raise FileNotFoundError(path)
        data = bytearray()
        remaining = inode.size
        for bid in inode.blocks:
            chunk_size = min(remaining, self.BLOCK_SIZE)
            data.extend(self.blocks[bid].data[:chunk_size])
            remaining -= chunk_size
        inode.atime = time.time()
        return bytes(data)

    def mkdir(self, path):
        parent_ino, name, existing = self._resolve(path)
        if existing: raise FileExistsError(path)
        inode = self._make_dir()
        self.dirs[parent_ino][name] = inode.ino
        self.dirs[inode.ino] = {'.': inode.ino, '..': parent_ino}
        self.inodes[parent_ino].nlinks += 1
        return inode

    def ls(self, path='/'):
        _, _, inode = self._resolve(path)
        if inode is None: raise FileNotFoundError(path)
        if inode.mode != 'd': return [(path.split('/')[-1], inode)]
        entries = self.dirs.get(inode.ino, {})
        result = []
        for name, ino in sorted(entries.items()):
            result.append((name, self.inodes[ino]))
        return result

    def unlink(self, path):
        parent_ino, name, inode = self._resolve(path)
        if inode is None: raise FileNotFoundError(path)
        if inode.mode == 'd': raise IsADirectoryError(path)
        del self.dirs[parent_ino][name]
        inode.nlinks -= 1
        if inode.nlinks <= 0:
            for bid in inode.blocks: self._free_block(bid)
            del self.inodes[inode.ino]

    def stat(self, path):
        _, _, inode = self._resolve(path)
        if inode is None: raise FileNotFoundError(path)
        return {"ino": inode.ino, "mode": inode.mode, "size": inode.size,
                "nlinks": inode.nlinks, "blocks": len(inode.blocks),
                "perms": oct(inode.perms)}

    def df(self):
        used = self.TOTAL_BLOCKS - len(self.free_blocks)
        return {"total_blocks": self.TOTAL_BLOCKS, "used": used,
                "free": len(self.free_blocks), "inodes": len(self.inodes),
                "usage": f"{used/self.TOTAL_BLOCKS*100:.1f}%"}

def main():
    print("=== Ext2-style Filesystem ===\n")
    fs = FileSystem()
    fs.mkdir("/home")
    fs.mkdir("/home/user")
    fs.mkdir("/etc")
    fs.create("/etc/hostname", b"localhost\n")
    fs.create("/home/user/hello.txt", b"Hello, World!\n")
    fs.create("/home/user/data.bin", bytes(range(256)) * 20)  # 5KB file

    print("Directory listing /:")
    for name, inode in fs.ls("/"):
        t = 'd' if inode.mode == 'd' else '-'
        print(f"  {t} {name:20s} size={inode.size:6d} ino={inode.ino}")

    print(f"\n/home/user/:")
    for name, inode in fs.ls("/home/user"):
        t = 'd' if inode.mode == 'd' else '-'
        print(f"  {t} {name:20s} size={inode.size:6d}")

    print(f"\nRead /etc/hostname: {fs.read('/etc/hostname').decode().strip()}")
    print(f"Read /home/user/hello.txt: {fs.read('/home/user/hello.txt').decode().strip()}")

    print(f"\nStat /home/user/data.bin: {fs.stat('/home/user/data.bin')}")
    print(f"df: {fs.df()}")

    fs.unlink("/home/user/hello.txt")
    print(f"\nAfter unlink hello.txt:")
    print(f"df: {fs.df()}")

if __name__ == "__main__":
    main()
