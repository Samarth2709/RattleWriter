//! Builds one patricia tree from the operations on stdin. See README.md.
#![allow(dead_code, unused_imports)]
mod alloc_check;
#[path = "src/keys.rs"]
mod keys;
#[path = "src/node.rs"]
mod node;

extern crate alloc;
use keys::{BorrowedBytes, Bytes};
use node::Node;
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

/// Boxed only so that the allocator check also notices a value that upstream's unsafe code loses or frees twice.
type Value = Box<i64>;

/// One line per node, parents before children and children before siblings.
fn dump(root: &Node<Value>, out: &mut String) {
    let mut stack = vec![(0, root)];
    while let Some((depth, node)) = stack.pop() {
        out.push_str(&format!("{} {} ", depth, node.flags().bits()));
        hex(node.label(), out);
        match node.value() {
            Some(v) => out.push_str(&format!(" {}\n", v)),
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

fn run<K: ?Sized + BorrowedBytes>(lines: std::str::Lines) -> String {
    let mut out = String::new();
    let mut root: Node<Value> = Node::root();
    for line in lines {
        let fields: Vec<&str> = line.split(' ').collect();
        match fields[0] {
            "insert" => {
                let key = unhex(fields[1]);
                match root.insert(K::from_bytes(&key), Value::new(fields[2].parse().unwrap())) {
                    Some(old) => out.push_str(&format!("old {}\n", old)),
                    None => out.push_str("new\n"),
                }
            }
            "dump" => dump(&root, &mut out),
            _ => panic!("unknown operation"),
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
        Some("bytes") => run::<[u8]>(lines),
        Some("str") => run::<str>(lines),
        _ => panic!("unknown kind of key"),
    };
    assert_eq!(alloc_check::live(), before + usize::from(out.capacity() > 0), "memory not freed");
    std::io::stdout().write_all(out.as_bytes()).unwrap();
}
