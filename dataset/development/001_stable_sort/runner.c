#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
typedef struct { int key, index; } Record;
#define SORT_NAME sorter
#define SORT_TYPE Record
#define SORT_CMP(x,y) (((x).key > (y).key) - ((x).key < (y).key))
#include "source/sort.h"
int main(int argc, char **argv) {
    int n = argc - 1, a[1024];
    if (n > 1024) return 2;
    for (int i = 0; i < n; i++) a[i] = atoi(argv[i+1]);
    Record items[1024];
    for (int i=0; i<n; i++) items[i]=(Record){a[i], i};
    sorter_merge_sort(items, n);
    for (int i=0; i<n; i++) printf("%d:%d ", items[i].key, items[i].index);
    return 0;
}
