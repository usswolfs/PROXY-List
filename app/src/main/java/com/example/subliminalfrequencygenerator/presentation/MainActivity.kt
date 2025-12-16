package com.example.subliminalfrequencygenerator.presentation

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            SubliminalFrequencyGeneratorTheme {
                MainScreen()
            }
        }
    }
}

@Composable
fun SubliminalFrequencyGeneratorTheme(content: @Composable () -> Unit) {
    val darkColorScheme = darkColorScheme(
        primary = androidx.compose.ui.graphics.Color(0xFFBB86FC),
        //secondary is deprecated
        //secondary = androidx.compose.ui.graphics.Color(0xFF03DAC6),
        background = androidx.compose.ui.graphics.Color(0xFF121212),
        surface = androidx.compose.ui.graphics.Color(0xFF121212),
        onPrimary = androidx.compose.ui.graphics.Color.Black,
        //onSecondary is deprecated
        //onSecondary = androidx.compose.ui.graphics.Color.Black,
        onBackground = androidx.compose.ui.graphics.Color.White,
        onSurface = androidx.compose.ui.graphics.Color.White,
    )

    MaterialTheme(
        colorScheme = darkColorScheme,
        typography = MaterialTheme.typography,
        shapes = MaterialTheme.shapes,
        content = content
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen() {
    Scaffold(
        topBar = {
            TopAppBar(title = { Text("Subliminal & Frequency Generator") })
        }
    ) { padding ->
        Surface(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding),
            color = MaterialTheme.colorScheme.background
        ) {
            Column(
                modifier = Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.Center,
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Button(onClick = { /* TODO */ }, modifier = Modifier.padding(8.dp)) {
                    Text("Make Subliminal")
                }
                Button(onClick = { /* TODO */ }, modifier = Modifier.padding(8.dp)) {
                    Text("Binaural Beats")
                }
                Button(onClick = { /* TODO */ }, modifier = Modifier.padding(8.dp)) {
                    Text("My Library")
                }
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
fun DefaultPreview() {
    SubliminalFrequencyGeneratorTheme {
        MainScreen()
    }
}
