//! Works on patricia maps and sets held in slots. One operation per line on stdin. See README.md.
#![allow(dead_code, unused_imports)]
mod alloc_check;
#[path = "src/map.rs"]
mod map;
#[path = "src/node.rs"]
mod node;
#[path = "src/set.rs"]
mod set;
#[path = "src/tree.rs"]
mod tree;

#[macro_use]
extern crate alloc;
use map::GenericPatriciaMap;
use node::Node;
use patricia_tree::{BorrowedBytes, Bytes};
use set::GenericPatriciaSet;
use std::fmt::Debug;
use std::io::{Read, Write};

#[global_allocator]
static CHECKED: alloc_check::Checked = alloc_check::Checked;

/// `-` is the empty byte string, anything else is lower-case hex.
fn unhex(field: &str) -> Vec<u8> {
    if field == "-" {
        return Vec::new();
    }
    let digit = |c: u8| if c <= b'9' { c - b'0' } else { c - b'a' + 10 };
    let mut out = Vec::new();
    for pair in field.as_bytes().chunks(2) {
        out.push(digit(pair[0]) * 16 + digit(pair[1]));
    }
    out
}

fn hex(bytes: &[u8], out: &mut String) {
    if bytes.is_empty() {
        out.push('-');
    }
    for b in bytes {
        out.push(char::from(b"0123456789abcdef"[usize::from(b >> 4)]));
        out.push(char::from(b"0123456789abcdef"[usize::from(b & 15)]));
    }
}

/// One line per node, parents before children and children before siblings.
fn dump<V>(root: &Node<V>, show: fn(&V) -> i64, out: &mut String) {
    let mut stack = vec![(0, root)];
    while let Some((depth, node)) = stack.pop() {
        out.push_str(&format!("{} {} ", depth, node.flags().bits()));
        hex(node.label(), out);
        match node.value() {
            Some(v) => out.push_str(&format!(" {}\n", show(v))),
            None => out.push_str(" none\n"),
        }
        if let Some(sibling) = node.sibling() {
            stack.push((depth, sibling));
        }
        if let Some(child) = node.child() {
            stack.push((depth + 1, child));
        }
    }
    out.push_str("end\n");
}

/// Boxed only so that the allocator check also notices a value that upstream's unsafe code loses or frees twice.
type Value = Box<i64>;

/// `<key> <value>`
fn entry(key: &[u8], value: i64, out: &mut String) {
    hex(key, out);
    out.push_str(&format!(" {}\n", value));
}

fn say(value: Option<i64>, out: &mut String) {
    match value {
        Some(v) => out.push_str(&format!("{}\n", v)),
        None => out.push_str("none\n"),
    }
}

fn on_maps<K>(f: &[&str], maps: &mut [GenericPatriciaMap<K, Value>], out: &mut String)
where
    K: Bytes + AsRef<K::Borrowed> + Debug,
    K::Borrowed: AsRef<K::Borrowed>,
{
    let number = |i: usize| f[i].parse::<i64>().unwrap();
    let m: usize = f[1].parse().unwrap();
    let bytes = match f[0] {
        "insert" | "remove" | "get" | "put" | "has" | "lcp" | "longest" | "putlongest" | "prefixes" | "prefixvalues" | "owned" | "prefix" | "putprefix" | "split" => unhex(f[2]),
        _ => Vec::new(),
    };
    let key: &K::Borrowed = K::Borrowed::from_bytes(&bytes);
    let pairs = |from: usize| -> Vec<(K, Value)> {
        f[from..].chunks(2).map(|p| (K::Borrowed::from_bytes(&unhex(p[0])).to_owned(), Value::new(p[1].parse().unwrap()))).collect()
    };
    let map = &mut maps[m];
    match f[0] {
        "new" => {
            *map = GenericPatriciaMap::default();
            out.push_str("ok\n");
        }
        "collect" => {
            *map = pairs(2).into_iter().collect();
            out.push_str("ok\n");
        }
        "extend" => {
            map.extend(pairs(2));
            out.push_str("ok\n");
        }
        "insert" => say(map.insert(key, Value::new(number(3))).map(|v| *v), out),
        "remove" => say(map.remove(key).map(|v| *v), out),
        "get" => say(map.get(key).map(|v| **v), out),
        "put" => say(map.get_mut(key).map(|v| std::mem::replace(&mut **v, number(3))), out),
        "has" => out.push_str(&format!("{}\n", map.contains_key(key))),
        "len" => out.push_str(&format!("{} {}\n", map.len(), map.is_empty())),
        "clear" => {
            map.clear();
            out.push_str("ok\n");
        }
        "lcp" => out.push_str(&format!("{}\n", map.longest_common_prefix_len(key))),
        "longest" => match map.get_longest_common_prefix(key) {
            Some((k, v)) => entry(k.as_bytes(), **v, out),
            None => out.push_str("none\n"),
        },
        "putlongest" => match map.get_longest_common_prefix_mut(key) {
            Some((k, v)) => entry(k.as_bytes(), std::mem::replace(&mut **v, number(3)), out),
            None => out.push_str("none\n"),
        },
        "clone" => {
            let copy = map.clone();
            maps[f[2].parse::<usize>().unwrap()] = copy;
            out.push_str("ok\n");
        }
        "split" => {
            let part = map.split_by_prefix(key);
            out.push_str(&format!("{} {}\n", map.len(), part.len()));
            maps[f[3].parse::<usize>().unwrap()] = part;
        }
        "dump" => dump(map.as_node(), |v| **v, out),
        "debug" => out.push_str(&format!("{:?}\n", map)),
        _ => {
            match f[0] {
                "iter" => map.iter().for_each(|(k, v)| entry(k.as_ref().as_bytes(), **v, out)),
                "itermut" => map.iter_mut().for_each(|(k, v)| entry(k.as_ref().as_bytes(), std::mem::replace(&mut **v, number(2)), out)),
                "keys" => map.keys().for_each(|k| {
                    hex(k.as_ref().as_bytes(), out);
                    out.push('\n');
                }),
                "values" => map.values().for_each(|v| say(Some(**v), out)),
                "valuesmut" => map.values_mut().for_each(|v| say(Some(std::mem::replace(&mut **v, number(2))), out)),
                "into" => std::mem::take(map).into_iter().take(f[2].parse().unwrap()).for_each(|(k, v)| entry(k.as_ref().as_bytes(), *v, out)),
                "prefixes" => map.common_prefixes(key).for_each(|(k, v)| entry(k.as_bytes(), **v, out)),
                "prefixvalues" => map.common_prefix_values(key).for_each(|v| say(Some(**v), out)),
                "owned" => map.common_prefix_values_owned(key.to_owned()).for_each(|v| say(Some(**v), out)),
                "prefix" => map.iter_prefix(key).for_each(|(k, v)| entry(k.as_ref().as_bytes(), **v, out)),
                "putprefix" => map.iter_prefix_mut(key).for_each(|(k, v)| entry(k.as_ref().as_bytes(), std::mem::replace(&mut **v, number(3)), out)),
                _ => panic!("unknown operation"),
            }
            out.push_str("end\n");
        }
    }
}

fn on_sets<K>(f: &[&str], sets: &mut [GenericPatriciaSet<K>], out: &mut String)
where
    K: Bytes + AsRef<K::Borrowed> + Debug,
    K::Borrowed: AsRef<K::Borrowed>,
{
    let s: usize = f[1].parse().unwrap();
    let bytes = match f[0] {
        "sinsert" | "sremove" | "shas" | "slcp" | "slongest" | "sprefix" | "ssplit" => unhex(f[2]),
        _ => Vec::new(),
    };
    let key: &K::Borrowed = K::Borrowed::from_bytes(&bytes);
    let items = || -> Vec<K> { f[2..].iter().map(|k| K::Borrowed::from_bytes(&unhex(k)).to_owned()).collect() };
    let mut item = |k: &[u8], out: &mut String| {
        hex(k, out);
        out.push('\n');
    };
    let set = &mut sets[s];
    match f[0] {
        "snew" => {
            *set = GenericPatriciaSet::default();
            out.push_str("ok\n");
        }
        "scollect" => {
            *set = items().into_iter().collect();
            out.push_str("ok\n");
        }
        "sextend" => {
            set.extend(items());
            out.push_str("ok\n");
        }
        "sinsert" => out.push_str(&format!("{}\n", set.insert(key))),
        "sremove" => out.push_str(&format!("{}\n", set.remove(key))),
        "shas" => out.push_str(&format!("{}\n", set.contains(key))),
        "slen" => out.push_str(&format!("{} {}\n", set.len(), set.is_empty())),
        "sclear" => {
            set.clear();
            out.push_str("ok\n");
        }
        "slcp" => out.push_str(&format!("{}\n", set.longest_common_prefix_len(key))),
        "slongest" => match set.get_longest_common_prefix(key) {
            Some(k) => item(k.as_bytes(), out),
            None => out.push_str("none\n"),
        },
        "sclone" => {
            let copy = set.clone();
            sets[f[2].parse::<usize>().unwrap()] = copy;
            out.push_str("ok\n");
        }
        "ssplit" => {
            let part = set.split_by_prefix(key);
            out.push_str(&format!("{} {}\n", set.len(), part.len()));
            sets[f[3].parse::<usize>().unwrap()] = part;
        }
        "sdump" => dump(set.as_node(), |_| 1, out),
        "sdebug" => out.push_str(&format!("{:?}\n", set)),
        _ => {
            match f[0] {
                "siter" => set.iter().for_each(|k| item(k.as_ref().as_bytes(), out)),
                "sprefix" => set.iter_prefix(key).for_each(|k| item(k.as_ref().as_bytes(), out)),
                "sinto" => std::mem::take(set).into_iter().take(f[2].parse().unwrap()).for_each(|k| item(k.as_ref().as_bytes(), out)),
                _ => panic!("unknown operation"),
            }
            out.push_str("end\n");
        }
    }
}

fn run<K>(lines: std::str::Lines) -> String
where
    K: Bytes + AsRef<K::Borrowed> + Debug,
    K::Borrowed: AsRef<K::Borrowed>,
{
    let mut out = String::new();
    let mut maps: Vec<GenericPatriciaMap<K, Value>> = (0..8).map(|_| GenericPatriciaMap::new()).collect();
    let mut sets: Vec<GenericPatriciaSet<K>> = (0..8).map(|_| GenericPatriciaSet::new()).collect();
    for line in lines {
        let fields: Vec<&str> = line.split(' ').collect();
        if fields[0].starts_with('s') && fields[0] != "split" {
            on_sets(&fields, &mut sets, &mut out);
        } else {
            on_maps(&fields, &mut maps, &mut out);
        }
    }
    out
}

fn main() {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    let before = alloc_check::live();
    let mut lines = input.lines();
    let out = match lines.next() {
        Some("bytes") => run::<Vec<u8>>(lines),
        Some("str") => run::<String>(lines),
        _ => panic!("unknown kind of key"),
    };
    assert_eq!(alloc_check::live(), before + usize::from(out.capacity() > 0), "memory not freed");
    std::io::stdout().write_all(out.as_bytes()).unwrap();
}
