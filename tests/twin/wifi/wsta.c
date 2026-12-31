// SPDX-License-Identifier: GPL-2.0-or-later
/* A Wi-Fi client in a network namespace of the twin, for hil_wifi_ppe.py.
 * wsta hold                    new network namespace, prints its pid, stays
 * wsta in PID CMD [ARG...]     run CMD in the namespace of PID
 * wsta echo N SIZE IP PORT     N requests over UDP one after the other, SIZE 0 for all
 *                              sizes from 1 to 1400; prints how many answers were right
 * wsta load SECS IP PORT       as many as it takes, 16 at a time, 1400 bytes each
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <fcntl.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

int main(int c, char **v)
{
	static unsigned char a[2048], b[2048];

	if (c == 2 && !strcmp(v[1], "hold")) {
		if (unshare(CLONE_NEWNET)) { perror("unshare"); return 1; }
		printf("PID=%d\n", getpid()); fflush(stdout);
		for (;;) pause();
	}
	if (c > 3 && !strcmp(v[1], "in")) {
		char p[64]; int fd;

		snprintf(p, sizeof(p), "/proc/%d/ns/net", atoi(v[2]));
		fd = open(p, O_RDONLY);
		if (fd < 0 || setns(fd, CLONE_NEWNET)) { perror("setns"); return 1; }
		execvp(v[3], v + 3); perror(v[3]); return 1;
	}
	if (c == 6 && !strcmp(v[1], "echo")) {
		struct sockaddr_in s = { .sin_family = AF_INET, .sin_port = htons(atoi(v[5])) }, me = { .sin_family = AF_INET, .sin_port = htons(45000) };
		struct timeval t = { 1, 0 };
		int n = atoi(v[2]), size = atoi(v[3]), f = socket(AF_INET, SOCK_DGRAM, 0), good = 0, bad = 0;

		inet_aton(v[4], &s.sin_addr);
		if (bind(f, (void *)&me, sizeof(me)) || connect(f, (void *)&s, sizeof(s))) { perror("socket"); return 1; }
		setsockopt(f, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof(t));
		for (int i = 0; i < n; i++) {
			int l = size ? size : 1 + i * 1399 / (n > 1 ? n - 1 : 1), r;

			for (int j = 0; j < l; j++) a[j] = i * 31 + j * 7;
			if (send(f, a, l, 0) != l) { bad++; continue; }
			r = recv(f, b, sizeof(b), 0);
			if (r == l && !memcmp(a, b, l)) good++; else if (r >= 0) bad++;
		}
		printf("GOOD=%d BAD=%d\n", good, bad);
		return 0;
	}
	if (c == 5 && !strcmp(v[1], "load")) {
		struct sockaddr_in s = { .sin_family = AF_INET, .sin_port = htons(atoi(v[4])) }, me = { .sin_family = AF_INET, .sin_port = htons(45000) };
		struct timeval t = { 0, 200000 }, now, end;
		int f = socket(AF_INET, SOCK_DGRAM, 0), good = 0, bad = 0, lost = 0;

		inet_aton(v[3], &s.sin_addr);
		if (bind(f, (void *)&me, sizeof(me)) || connect(f, (void *)&s, sizeof(s))) { perror("socket"); return 1; }
		setsockopt(f, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof(t));
		gettimeofday(&end, NULL); end.tv_sec += atoi(v[2]);
		for (int i = 0; gettimeofday(&now, NULL), timercmp(&now, &end, <); i++) {
			memset(a, i, 1400);
			for (int j = 0; j < 16; j++) { a[0] = j; send(f, a, 1400, 0); }
			for (int j = 0; j < 16; j++) {
				int r = recv(f, b, sizeof(b), 0);

				if (r < 0) { lost += 16 - j; break; }
				a[0] = b[0];
				if (r == 1400 && !memcmp(a, b, 1400)) good++; else bad++;
			}
		}
		printf("GOOD=%d BAD=%d LOST=%d\n", good, bad, lost);
		return 0;
	}
	fprintf(stderr, "usage: see the source\n");
	return 2;
}
