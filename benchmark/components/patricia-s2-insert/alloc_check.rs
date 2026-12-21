//! Not part of the program to port, and no effect on its output. This allocator checks upstream's unsafe code: a block freed
//! twice or with the wrong layout, or never freed, aborts the run. Fresh and freed memory is filled with fixed patterns.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering};

pub struct Checked;

static LIVE: AtomicUsize = AtomicUsize::new(0);
const HEAD: usize = 32; // size, alignment, mark, unused
const MARK: usize = 0x5ea1_ed00;

/// Number of blocks allocated and not yet freed.
pub fn live() -> usize {
    LIVE.load(Ordering::SeqCst)
}

fn outer(layout: Layout) -> Layout {
    assert!(layout.align() <= HEAD);
    Layout::from_size_align(layout.size() + HEAD, HEAD).unwrap()
}

unsafe impl GlobalAlloc for Checked {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        unsafe {
            let base = System.alloc(outer(layout));
            if base.is_null() {
                return base;
            }
            let head = base as *mut usize;
            head.write(layout.size());
            head.add(1).write(layout.align());
            head.add(2).write(MARK);
            base.add(HEAD).write_bytes(0xAA, layout.size());
            LIVE.fetch_add(1, Ordering::SeqCst);
            base.add(HEAD)
        }
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        unsafe {
            let base = ptr.sub(HEAD);
            let head = base as *mut usize;
            if head.add(2).read() != MARK || head.read() != layout.size() || head.add(1).read() != layout.align() {
                std::process::abort();
            }
            base.write_bytes(0xDD, HEAD + layout.size());
            LIVE.fetch_sub(1, Ordering::SeqCst);
            System.dealloc(base, outer(layout));
        }
    }
}
