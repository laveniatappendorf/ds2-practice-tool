using System.Runtime.InteropServices;

namespace DS2PracticeTool.Core;

/// <summary>Finds every live character: the allocation that holds the player's PlayerCtrl also holds the map's
/// characters (Boss Arena, 2026-10-30), so it is searched for 8-byte-aligned copies of the CharacterCtrl and
/// PlayerCtrl vtables. A destroyed object has had its vtable reset to a base class by its destructors, so a match is a
/// live object; each one is also checked for a sane HP block. The player's own PlayerCtrl is left out.
/// NOT USED since 11 Nov 2026: the engine reads the game's own list (Game.Characters, CharacterManager), which the
/// view DLL proved live; an always-on search was the suspect in the Cheat Engine table's 10 Nov hang. Kept for
/// reference and its offline test.</summary>
public sealed class CharacterScanner(Game game)
{
    public List<ulong> Scan(ulong playerCtrl)
    {
        var res = new List<ulong>();
        if (playerCtrl == 0) return res;
        var vts = Game.ChrClasses.Select(c => game.Image.VtableOf(c)).Where(v => v != 0).ToArray();
        if (vts.Length == 0) return res;
        const int Chunk = 1 << 24;
        _buf ??= new byte[Chunk];
        foreach (var (start, size) in game.M.AllocationOf(playerCtrl))
        {
            for (ulong off = 0; off < size; off += Chunk)
            {
                int n = (int)Math.Min((ulong)Chunk, size - off);
                var blk = _buf;
                try { game.M.ReadInto(start + off, blk, n); } catch (MemoryException) { continue; }
                var q = MemoryMarshal.Cast<byte, ulong>(blk.AsSpan(0, n & ~7));
                ulong v0 = vts[0], v1 = vts[^1];
                for (int i = 0; i < q.Length;)
                {
                    int k = q[i..].IndexOfAny(v0, v1);           // vectorised search for either vtable
                    if (k < 0) break;
                    i += k;
                    ulong a = start + off + (ulong)(8 * i);
                    if (a != playerCtrl && Sane(a)) res.Add(a);
                    i++;
                }
            }
        }
        return res;
    }

    byte[]? _buf;

    bool Sane(ulong chr)
    {
        try
        {
            var b = game.M.Read(chr + Game.HpOff, 16);
            int hp = BitConverter.ToInt32(b, 0), max = BitConverter.ToInt32(b, 8), cap = BitConverter.ToInt32(b, 12);
            return max > 0 && max < 10_000_000 && cap >= 0 && hp <= Math.Max(max, cap) + 1 && hp > -1_000_000;
        }
        catch (MemoryException) { return false; }
    }
}
